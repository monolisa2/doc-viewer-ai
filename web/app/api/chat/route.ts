import { handle, HttpError, isUuid, notFound, requireUserId } from "@/lib/api";
import { sql } from "@/lib/db";
import { consume, refund } from "@/lib/usage";
import { hybridSearch } from "@/lib/search";
import { NOT_FOUND, isNotFoundAnswer, rewriteQuestion, streamAnswer, type Turn } from "@/lib/llm";
import { extractCitations } from "@/lib/citations";
import { env } from "@/lib/env";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const HISTORY_TURNS = 3;

// POST /api/chat  { conversationId?, question, documentIds? }
//              또는 { conversationId, regenerate: true, documentIds? } — 마지막 답을 다시 만든다.
// SSE 이벤트: meta {conversationId} → token {t}* → citations {citations} → done {messageId}
export const POST = handle(async (req: Request) => {
  const userId = await requireUserId();
  let body: { conversationId?: unknown; question?: unknown; documentIds?: unknown; regenerate?: unknown };
  try {
    body = await req.json();
  } catch {
    throw new HttpError(400, "JSON 본문이 필요합니다.");
  }
  const regenerate = body.regenerate === true;
  let question = typeof body.question === "string" ? body.question.trim() : "";
  if (!regenerate) {
    if (!question) throw new HttpError(400, "질문을 입력하세요.");
    if (question.length > 2000) throw new HttpError(400, "질문은 2000자까지 쓸 수 있습니다.");
  } else if (body.conversationId == null) throw new HttpError(400, "다시 만들 대화가 없습니다.");

  // 문서 범위: 선택한 문서가 모두 내 것인지 확인한다(하나라도 아니면 404).
  let documentIds: string[] | undefined;
  if (body.documentIds != null) {
    if (!Array.isArray(body.documentIds) || body.documentIds.some((d) => typeof d !== "string" || !isUuid(d))) throw notFound();
    documentIds = [...new Set(body.documentIds as string[])];
    if (documentIds.length > 100) throw new HttpError(400, "문서는 한 번에 100개까지 고를 수 있습니다.");
    if (documentIds.length) {
      const own = await sql`SELECT id FROM documents WHERE user_id = ${userId} AND id = ANY(${documentIds}::uuid[])`;
      if (own.length !== documentIds.length) throw notFound();
    } else documentIds = undefined;
  }

  // 이어지는 대화면 내 대화인지 확인하고 직전 3턴을 불러온다.
  let conversationId: string | null = null;
  let history: Turn[] = [];
  let replaceId: number | null = null; // 다시 만들기: 바꿔 쓸 마지막 답의 id
  if (body.conversationId != null) {
    if (typeof body.conversationId !== "string" || !isUuid(body.conversationId)) throw notFound();
    const [conv] = await sql`SELECT id FROM conversations WHERE id = ${body.conversationId} AND user_id = ${userId}`;
    if (!conv) throw notFound();
    conversationId = conv.id;
    const rows = await sql<(Turn & { id: string })[]>`
      SELECT id, role, content FROM messages WHERE conversation_id = ${conversationId} AND user_id = ${userId}
      ORDER BY id DESC LIMIT ${HISTORY_TURNS * 2 + 2}`;
    if (regenerate) {
      // 맨 끝이 [질문, 답] 한 쌍이어야 한다. 그 질문으로 다시 묻고, 답만 새로 바꾼다.
      const [last, prev] = rows;
      if (!last || !prev || last.role !== "assistant" || prev.role !== "user") throw new HttpError(400, "다시 만들 답이 없습니다.");
      replaceId = Number(last.id);
      question = prev.content;
      rows.splice(0, 2);
    }
    history = rows.slice(0, HISTORY_TURNS * 2).reverse().map((r) => ({ role: r.role, content: r.content }));
  }

  await consume(userId, "questions"); // 한도를 넘으면 429

  if (!conversationId) {
    const [c] = await sql`INSERT INTO conversations (user_id, title) VALUES (${userId}, ${question.slice(0, 60)}) RETURNING id`;
    conversationId = c.id as string;
  }
  const convId = conversationId;

  const enc = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      const send = (event: string, data: unknown) =>
        controller.enqueue(enc.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
      let answered = false;
      try {
        send("meta", { conversationId: convId });
        const standalone = await rewriteQuestion(history, question);
        const excerpts = await hybridSearch(userId, standalone, documentIds);
        // 개발 로그인 모드(로컬 평가)에서만 검색 결과(위치·본문)를 알려 LLM과 무관한 검색 품질을 따로 잴 수 있게 한다.
        if (env.devLogin) send("retrieved", { sources: excerpts.map((e) => ({ filename: e.filename, page: e.page, content: e.content })) });
        let answer = "";
        for await (const t of streamAnswer(history, question, excerpts)) {
          answer += t;
          answered = true;
          send("token", { t });
        }
        answer = answer.trim() || NOT_FOUND;
        // 부분 답변("…그 부분은 찾지 못했습니다")도 출처를 살린다. 답 전체가 '찾지 못했습니다'일 때만 출처가 없다.
        const citations = isNotFoundAnswer(answer) ? [] : extractCitations(answer, excerpts);
        send("citations", { citations });
        const saved = replaceId != null
          ? (await sql`
              UPDATE messages SET content = ${answer}, citations = ${JSON.stringify(citations)}::jsonb, created_at = now()
              WHERE id = ${replaceId} AND user_id = ${userId} RETURNING id`)[0]
          : await sql.begin(async (tx) => {
          await tx`INSERT INTO messages (conversation_id, user_id, role, content) VALUES (${convId}, ${userId}, 'user', ${question})`;
          const [m] = await tx`
            INSERT INTO messages (conversation_id, user_id, role, content, citations)
            VALUES (${convId}, ${userId}, 'assistant', ${answer}, ${JSON.stringify(citations)}::jsonb) RETURNING id`;
          return m;
        });
        send("done", { messageId: Number(saved?.id) });
      } catch (e) {
        console.error("[chat] failed:", e instanceof Error ? (process.env.NODE_ENV === "production" ? e.message : e.stack) : e); // 질문·문서 본문은 로그에 남기지 않는다
        if (!answered) await refund(userId, "questions").catch(() => {});
        send("error", { error: "답변을 만드는 중 오류가 발생했습니다. 잠시 후 다시 시도하세요." });
      } finally {
        controller.close();
      }
    },
  });
  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
});
