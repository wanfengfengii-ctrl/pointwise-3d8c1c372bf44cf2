# 《纸灯》双支布景接力

台口 S 签收布景提示后，左右两翼可各自办理。每翼的尾岗交出实际首执，汇合岗 J 收齐后签给末岗 T。示例使用 `samples/split-relay.json`，剧目和提示沿用工作日资料。

## 发布和发单

`POST /routes/preview` 与 `POST /routes` 接受下列双支资料。发布另带原有的 `route` 和 `version`。

```json
{"category":"props","split":{"start":"S","left":["L"],"right":["R"],"join":"J"},"terminal":"T"}
```

`left` 和 `right` 是非空的有序岗位数组。台口、两支各岗、汇合岗和末岗互异，全部按原线路规则检查类别资格。双支入参使用 `split`，线性入参使用 `stations`。同时提供两个字段或字段形态错误返回 400。空支、重复岗位或资格不足返回 422。合法占号仍返回 409。

双支预览、发布和按版领取保留 `split`，并照旧返回 `stations` 和带整数 `position` 的 `stops`。展示顺序为台口、左支原序、右支原序、汇合岗、末岗，位置从 1 开始。按原接口开轮、装载各岗轮视图及发单。双支原单含相同的 `split` 和 `stations`，与本站已装载的固定发布版核对。发行其他版不改变已开的轮和已发原单。

## 实收和接续

仍向各自工位的 `POST /receipts` 交 `station`、`issue`、`request` 和 `previous`。台口用 `previous: null` 实收，响应的 `next_stations` 按左右次序给出两支首岗。两个支首均使用同一张原单的台口首执。支内每岗用本支紧邻前岗的首执，尾岗的 `next_station` 为 J。支内的实收资格与另一支的进度无关。除台口的双去向外，成功响应仍用 `receipt` 和 `next_station`，末岗的 `next_station` 为 `null`。

J 未汇合时，`previous` 带任一支实际尾岗首执且尚未提交 `continuation`，有效时返回 202 和非空字符串 `continuation`。此时该原单在 J 的 `GET /facts/{id}` 仍返回 404，且接续凭据不能用于办理 T。舞监可以离线。J 用原目录重开后，接班人用同一原单、另一支完整尾岗首执作为 `previous`，并原样提交 `continuation`，即可完成接续。请求无需另带第一支的原始首执。有效的左右到达顺序都可办理。

两份实据要分别来自本单固定版的左右支尾。错单、错版、错岗、同支补交或不可核的接续凭据返回 409，不改变已接纳的交证或正式实收。202 无须占用成功请求号，可沿用该请求号完成交接。J 齐证后返回 200、唯一 J 首执及 `next_station` 为 T。J 首执仍可由 `GET /facts/{id}` 读取，`previous_id` 为 `null`，`previous_ids` 为 `{"left":"左支尾首执编号","right":"右支尾首执编号"}`。这两份实际引用随首执一同核验，顺序由支路决定。T 用 J 的完整首执办理。工位内成功请求按原轮号和请求号复领，同请求但原单、前证或接续凭据改变返回 409，拒绝不造成新的首执。

## 查单和结轮

双支 `GET /issues/{id}` 沿用 `issue`、`receipts`、`state` 和 `next_station`，新增 `branches` 对象。`branches.left` 与 `branches.right` 各为该支首个未核齐岗位的 `{"station":岗位号,"state":"missing"或"pending"}`，支路核齐时为 `null`。确认该岗没有正式首执为 `missing`，暂不可取得或与前证不符为 `pending`。台口未核齐时，两支首岗均为待核。台口核齐后两支独立核对，单支缺口之后的本支事实暂不计入已核实收。`receipts` 按固定展示顺序列各已核首执。`state` 和 `next_station` 对应展示顺序中的首个未核齐岗位，全部核齐为 `settled` 和 `null`。查单只读。

只有两支各自核齐且 J 首执明确引用这两个已核支尾，J 才计入进度。双证不符时 J 为 `pending`。末岗须确实承接该 J 首执。任何欠件或待核都让结轮返回 202。齐备后通过原结轮入口签存，按原单首发顺序排列，保留各 J 首执的 `previous_ids`，重开可按原清单号复领。线性线路的请求、响应、旧库记录及原回归继续有效。

## 联排样例

装载样例并签发两张原单。先办第一张的 S、R，舞监应读到 S、R，左为 `missing`、右为 `null`。左翼服务暂不可达时，左为 `pending`，右翼仍可见。停舞监，先向 J 交 R 并取得接续凭据。重开 J 后，凭本单的 L 和该凭据办理。另一张单先交 L，用于对照左右交证顺序和错单凭据。交换两单凭据或用同侧首执补交须拒绝。汇合成功回包失答后按原参复投，取得同一汇合首执。后一张先到 T，结轮仍欠第一张的 T。第一张到 T 后，清单仍把第一张列在前面，并保留两张单各自的两支首执编号。

`python3 -B split_fixture.py fixture` 用同一组工位和台词走完整线性对照。新增能力完成后，可用 `python3 -B split_fixture.py verify` 运行原回归和双支核验，用 `python3 -B split_fixture.py demo` 展示先到的右翼、汇合及重开后的清单。交付时让 `.pointwise-runtime.json` 的 `verify` 和 `demo` 分别接通这些业务用途。沿用现有 `version`、`kind` 和 `setup` 的参数数组格式，回归或双支核验失败须返回非零退出码。
