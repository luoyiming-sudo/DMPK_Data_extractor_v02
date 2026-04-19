PK Data Extractor 发布说明
=========================

一、软件简介
------------
本工具用于从药代动力学（PK）质谱原始 Excel 数据中提取 Unknown 样品，
自动生成标准化的 IV / PO 药时数据表，并输出统计列（Mean、SD、CV%）。

本版本为绿色免安装版，发布内容为：
1) PK_Data_Extractor.exe
2) config.json

请务必将 config.json 与 exe 放在同一目录。


二、运行方式
------------
1. 双击 PK_Data_Extractor.exe 启动。
2. 在界面中选择输入 Excel 文件（支持拖拽）。
3. 选择输出 Excel 文件路径。
4. 点击“开始提取”。
5. 等待日志区显示完成提示。


三、配置文件说明（config.json）
-----------------------------
config.json 可直接用记事本修改，常用字段如下：

- tool_name      工具名称（用于界面标题/备注页）
- version        版本号
- update_date    更新日期
- author         作者
- email          联系邮箱
- wechat         微信/企业微信
- footer_text    界面底部反馈文案
- output_comment 输出 Excel 的“备注”sheet 文案

示例：
{
  "tool_name": "PK Data Extractor",
  "version": "1.0.0",
  "update_date": "2026-04-13",
  "author": "张三",
  "email": "zhangsan@example.com",
  "wechat": "zhangsan_pk",
  "footer_text": "问题反馈 / 需求建议 -> zhangsan@example.com",
  "output_comment": "本报告由PK Data Extractor v1.0.0生成，如有疑问请联系 zhangsan@example.com"
}


四、输入与输出规则
-----------------
输入：
- 支持 .xlsx / .xls
- 自动定位 sheet 名中包含“Raw Data”的工作表
- 仅处理 Sample Type = Unknown 的行
- Use Record 仅剔除明确为 0 的记录

输出：
- 生成 Excel，包含：
  1) IV sheet
  2) PO sheet
  3) 备注 sheet（内置联系信息）
- 表格结构：行=Time(h)，列=动物编号，单元格=浓度
- 附加统计列：Mean、SD、CV%
- 浓度中的 "No Peak" 会按文本保留在输出中


五、日志文件
-----------
每次导出都会在输出文件同目录生成日志文件：
文件名格式：输出文件名.log.txt

日志包含：
- 选中的 Raw Data sheet
- Unknown 筛选数量
- 去重后保留数量
- IV/PO 分组数量与透视表维度
- 错误信息（如解析失败、列缺失）


六、常见问题
-----------
1) 无法启动 exe
   - 请确认与 config.json 同目录
   - 路径不要含特殊权限限制
   - 尝试右键“以管理员身份运行”

2) 结果为空（IV/PO 无数据）
   - 检查输入是否为 Raw Data 原始表
   - 检查 Sample Type 是否为 Unknown
   - 检查样品命名是否包含给药途径、时间点、动物编号
   - 查看 .log.txt 定位原因

3) 输出与预期不一致
   - 请保留输入文件与生成的 .log.txt
   - 联系开发者进行排查


七、反馈方式
-----------
如有问题或新增需求，请联系：
- 邮箱：见软件底部状态栏或 config.json 的 email 字段
- 微信/企业微信：见 config.json 的 wechat 字段

建议反馈时附带：
1) 输入文件示例（可脱敏）
2) 输出文件
3) 对应 .log.txt
4) 问题描述与预期结果

