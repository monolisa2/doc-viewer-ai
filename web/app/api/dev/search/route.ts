import { handle, HttpError, notFound, requireUserId } from "@/lib/api";
import { env } from "@/lib/env";
import { hybridSearch } from "@/lib/search";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// POST /api/dev/search { question, rerank?: boolean, k?: number }
// 개발 로그인 모드(AUTH_DEV_LOGIN=1, 로컬 평가)에서만 열린다. LLM 없이 검색 순위만 잰다(eval/retrieval_eval.mjs).
// 운영 설정에서는 404. 내 문서만 검색하는 것은 /api/chat 과 같다.
export const POST = handle(async (req: Request) => {
  if (!env.devLogin) throw notFound();
  const userId = await requireUserId();
  const body = (await req.json().catch(() => null)) as { question?: unknown; rerank?: unknown; k?: unknown } | null;
  const question = typeof body?.question === "string" ? body.question.trim() : "";
  if (!question || question.length > 2000) throw new HttpError(400, "질문을 입력하세요.");
  const k = typeof body?.k === "number" && body.k >= 1 && body.k <= 50 ? Math.floor(body.k) : undefined;
  const t0 = Date.now();
  const excerpts = await hybridSearch(userId, question, undefined, { rerank: body?.rerank !== false, finalK: k });
  return Response.json({
    ms: Date.now() - t0,
    results: excerpts.map((e) => ({ filename: e.filename, page: e.page, locator: e.locator, rrf: e.score, rerankScore: e.rerankScore ?? null })),
  });
});
