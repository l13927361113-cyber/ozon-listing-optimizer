# OZON商品文案 / OZON Listing 优化 V1.6.1

独立于北极星进销存的 OZON Listing 工作台。

- 新商品：电动工具零件（默认入口）、整机、其他商品；独立商品类型。
- 旧商品 Listing 优化、零件号查询、文案库与原记录修订。
- ChatGPT Plus 手动联网核验：工作台负责整理指令、导入唯一完整JSON；无需额外 API Key。付费 API 为独立可选入口。
- 零件号识别支持字母开头、纯数字、带连字符及混合编号；档案零件号可手动修正，实际商品文案通过原记录修订同步。
- 牧田专项反向查找适配机型及有证据的替代编号；得伟/史丹利优先中国区、交叉地区与Type；博世核对裸机编码；麦太保核对订货号。
- 保持 Part0–Part8、俄文简介最多6000字符、30个独立标签及既定固定保修。新零件导入核对实际主零件号；不匹配不保存。风险未通过的有效 JSON 只保存为待核验草稿。
- 未保存的 JSON 按当前商品身份恢复，成功保存后清除对应草稿。旧的按页面缓存不会自动加载。
- Neon PostgreSQL / 本地 SQLite，无需数据库迁移。

## 部署
将源码上传原 GitHub 仓库，Render 使用原有部署配置；保留 Neon DATABASE_URL 和现有环境变量。不要把真实 API Key 或数据库凭据提交到 GitHub。此源码包不自动部署。

本地运行：安装 requirements.txt 依赖后 flask --app app run，无 DATABASE_URL 时使用本地 SQLite。回归测试：python -m pytest（需 pytest；测试使用独立内存数据库）。
