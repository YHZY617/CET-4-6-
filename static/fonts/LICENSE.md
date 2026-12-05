# 字体许可说明

本目录中的 woff2 是 **Noto Sans CJK SC** 与 **Noto Serif CJK SC**（Google 发布，SIL Open Font License 1.1）的**子集**，不是完整 CJK 字体，请勿再打包完整 TTC。

## 覆盖范围

- 拉丁字母、数字、常用西文与中文标点、全角字符
- GB2312 范围内的简体汉字（约 6763 个汉字），足够界面文案、词表释义和常见阅读材料
- 字重：Sans / Serif 各提供 Regular 与 Bold，三套主题共用这四份文件

界面里若出现极生僻字或繁体、日韩专属汉字，会回退到系统字体栈（见 `tokens.css` 的 `--sans` / `--serif`）。

## 为什么家族名是 CET Sans SC / CET Serif SC

SIL OFL 对保留字体名（Reserved Font Name，Noto 系列包含 “Noto”）有限制：修改后的字体不得继续使用保留名。子集化属于修改，因此：

- 文件名仍标明来源：`NotoSansSC-*.woff2`、`NotoSerifSC-*.woff2`
- 字体内部家族名和 CSS `font-family` 使用 `CET Sans SC`、`CET Serif SC`

完整 OFL 文本见同目录 `OFL.txt`。版权仍归原作者；本子集未改变许可条款。
