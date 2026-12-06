import { RestClient } from "../src/client/rest";
import { deliveryNotice } from "../src/lib/mailbox";
import assert from "node:assert/strict";
import { test } from "node:test";
import { formatMessage, i18n, message, resolveLanguage } from "../src/i18n";
import en from "../src/locales/en.json";
import zh from "../src/locales/zh.json";

test("manual language takes priority, otherwise match browser preferences in order", () => {
  assert.equal(resolveLanguage("en", ["zh-CN"]), "en");
  assert.equal(resolveLanguage(null, ["fr-FR", "zh-Hant", "en-US"]), "zh-CN");
  assert.equal(resolveLanguage("invalid", ["en-GB", "zh-CN"]), "en");
  assert.equal(resolveLanguage(null, ["fr"]), "en");
});

test("both catalogs define the same messages and interpolation variables", () => {
  assert.deepEqual(Object.keys(zh).sort(), Object.keys(en).sort());
  for (const key of Object.keys(en) as Array<keyof typeof en>) {
    assert.deepEqual(zh[key].match(/{{\w+}}/g)?.sort(), en[key].match(/{{\w+}}/g)?.sort(), key);
  }
});

test("pending feedback follows language changes and preserves external text", async () => {
  const feedback = message("reasonDetail", { reason: message("sendRejected"), detail: "原始 diagnostic" });
  await i18n.changeLanguage("en");
  assert.match(formatMessage(feedback), /SEND REJECTED.*原始 diagnostic/);
  await i18n.changeLanguage("zh-CN");
  assert.match(formatMessage(feedback), /投递被拒绝.*原始 diagnostic/);
});

test("a Chinese interface keeps the member endpoint and HTTP verb intact", async (context) => {
  await i18n.changeLanguage("zh-CN");
  context.mock.method(globalThis, "fetch", async (url: string, init: RequestInit) => {
    assert.equal(url, "/admin/config/agents/member%2Fa");
    assert.equal(init.method, "DELETE");
    return new Response("{}");
  });
  await new RestClient().deleteAgent("member/a");
});

test("delivery feedback can switch language after the receipt arrives", async () => {
  const receipt = deliveryNotice({
    request_id: "r", mail_id: "m", local_recipients: ["alice"], message: "原始回执",
    gateways: [{ address: "gateway", status: "failed", error: "original detail" }],
  });
  await i18n.changeLanguage("zh-CN");
  assert.match(formatMessage(receipt), /存入 alice.*网关 gateway 投递失败：original detail/);
  await i18n.changeLanguage("en");
  assert.match(formatMessage(receipt), /mailbox of alice.*gateway gateway failed: original detail/);
});
