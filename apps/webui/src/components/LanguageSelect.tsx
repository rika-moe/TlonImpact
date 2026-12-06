import type { ReactElement } from "react";
import { useTranslation } from "react-i18next";
import { selectLanguage } from "../i18n";

export function LanguageSelect(): ReactElement {
  const { i18n } = useTranslation();
  return (
    <select className="btn language-select" aria-label="界面语言 / Interface language"
      value={i18n.language} onChange={(event) => selectLanguage(event.target.value === "en" ? "en" : "zh-CN")}>
      <option value="zh-CN" lang="zh-CN">简体中文</option>
      <option value="en" lang="en">English</option>
    </select>
  );
}
