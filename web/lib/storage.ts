// 파일 저장소. 지금은 로컬 볼륨(FILE_STORAGE_DIR)이고, 나중에 S3 호환 저장소로 바꿀 때는
// 같은 인터페이스(FileStorage)를 구현한 클래스를 하나 더 만들어 getStorage()에서 고르면 된다.
// 키 규칙: {userId}/{documentId}/original.{ext}, {userId}/{documentId}/converted.pdf
import fs from "node:fs";
import fsp from "node:fs/promises";
import path from "node:path";
import { Readable } from "node:stream";
import { env } from "./env";

export interface FileStorage {
  put(key: string, data: Uint8Array): Promise<void>;
  /** 웹 스트림과 크기. 없으면 null */
  get(key: string): Promise<{ stream: ReadableStream<Uint8Array>; size: number } | null>;
  deletePrefix(prefix: string): Promise<void>;
}

class LocalStorage implements FileStorage {
  constructor(private root: string) {}

  private resolve(key: string) {
    const p = path.resolve(this.root, key);
    if (!p.startsWith(path.resolve(this.root) + path.sep)) throw new Error("invalid storage key");
    return p;
  }

  async put(key: string, data: Uint8Array) {
    const p = this.resolve(key);
    await fsp.mkdir(path.dirname(p), { recursive: true });
    const tmp = `${p}.tmp-${process.pid}`;
    await fsp.writeFile(tmp, data);
    await fsp.rename(tmp, p);
  }

  async get(key: string) {
    const p = this.resolve(key);
    try {
      const st = await fsp.stat(p);
      const stream = Readable.toWeb(fs.createReadStream(p)) as ReadableStream<Uint8Array>;
      return { stream, size: st.size };
    } catch {
      return null;
    }
  }

  async deletePrefix(prefix: string) {
    await fsp.rm(this.resolve(prefix), { recursive: true, force: true });
  }
}

let storage: FileStorage | null = null;
export function getStorage(): FileStorage {
  storage ??= new LocalStorage(env.fileStorageDir);
  return storage;
}

export const originalKey = (userId: string, docId: string, ext: string) => `${userId}/${docId}/original.${ext}`;
export const userPrefix = (userId: string) => userId;
export const docPrefix = (userId: string, docId: string) => `${userId}/${docId}`;
/** ownerPrefix: 회원은 userId, 비회원은 guests/{guestId} */
export const convPrefix = (ownerPrefix: string, convId: string) => `${ownerPrefix}/conversions/${convId}`;
