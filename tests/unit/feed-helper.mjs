// 시험용 업데이트 목록 만들기(시험마다 새 키).
import crypto from 'node:crypto';

export const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');

export function newKey() {
  const { publicKey, privateKey } = crypto.generateKeyPairSync('ed25519');
  return { privateKey, pub: publicKey.export({ format: 'der', type: 'spki' }).subarray(-32).toString('base64') };
}

/** 목록 글. payload는 객체 또는 이미 만든 글. */
export function sign(payload, key, id) {
  const text = typeof payload === 'string' ? payload : JSON.stringify(payload);
  return JSON.stringify({ payload: text, signing_key_id: id, signature: crypto.sign(null, Buffer.from(text, 'utf8'), key.privateKey).toString('base64') });
}

/** 내용으로 목록의 파일 항목을 만든다. cut: 조각 크기. */
export function fileEntry(name, data, dir, cut = data.length) {
  const parts = [];
  for (let i = 0; i * cut < data.length; i += 1) {
    const d = data.subarray(i * cut, (i + 1) * cut);
    parts.push({ path: `${dir}/${name}${data.length > cut ? `.${String(i + 1).padStart(3, '0')}` : ''}`, size: d.length, sha256: sha(d) });
  }
  return { name, size: data.length, sha256: sha(data), parts };
}

export function payload(over = {}) {
  const f = (name, dir) => fileEntry(name, Buffer.from(name), dir);
  const model = (role) => ({ sha256: sha(Buffer.from(role)), files: [f(`${role}.gguf`, `models/${role}`), f('NOTICE', `models/${role}`)] });
  return {
    type: 'update-feed', format: 1, sequence: 7, created_at: '2027-01-10T00:00:00Z',
    app: { version: '0.1.530', notes: ['가상 변경'], file: f('setup.bin', 'app/0.1.530') },
    models: { embed: model('embed'), rerank: model('rerank'), llm: model('llm') },
    content: { version: '2027.110.1', min_app_version: '0.1.500', file: f('2027.110.1.bin', 'content') },
    ...over,
  };
}
