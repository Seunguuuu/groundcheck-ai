import assert from "node:assert/strict";
import { access, readFile } from "node:fs/promises";
import test from "node:test";

test("GroundCheck 제품 화면과 배포 산출물이 존재한다", async () => {
  const [page, component, layout, packageJson] = await Promise.all([
    readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
    readFile(new URL("../app/components/VerifierApp.tsx", import.meta.url), "utf8"),
    readFile(new URL("../app/layout.tsx", import.meta.url), "utf8"),
    readFile(new URL("../package.json", import.meta.url), "utf8"),
  ]);

  assert.match(page, /VerifierApp/);
  assert.match(component, /답변보다, 근거를 확인하세요/);
  assert.match(component, /검증 흐름 안내/);
  assert.match(component, /검증 시작/);
  assert.match(component, /role="dialog"/);
  assert.match(layout, /GroundCheck/);
  assert.doesNotMatch(page + component + layout, /codex-preview/);
  assert.doesNotMatch(packageJson, /react-loading-skeleton/);

  await access(new URL("../dist/server/index.js", import.meta.url));
  await access(new URL("../public/og.png", import.meta.url));
});
