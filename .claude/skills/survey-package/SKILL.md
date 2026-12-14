---
name: survey-package
description: rg-survey 問卷匯入包（.zip）的格式規格與打包方式。要把草擬的問卷（文字、Word、表格、口頭需求等）轉成可在 rg-survey 後台「匯入問卷（.zip）」直接上傳的檔案，或要讀懂、修改從 rg-survey 匯出的 .zip 時使用。內含規格、範例與檢查打包工具 pack_survey.py。
---

# rg-survey 問卷匯入包規格（format: rg-survey, version: 1）

這份文件說明如何產生一個 `.zip`，讓管理員在 rg-survey 後台按「⇪ 匯入問卷（.zip）」上傳後，直接建立問卷，不必在網頁上逐題編輯。

- 匯入後一律建立為**新的草稿問卷**，不會覆蓋既有問卷；管理員檢查後再自行發布。
- 從 rg-survey 後台「匯出 .zip」得到的檔案也是同一種格式，可以直接修改後再匯入（例如搬到另一台伺服器）。
- 本目錄的 `pack_survey.py` 可以檢查與打包（只需要 Python 3.9 以上，不用安裝任何套件），**交付前一定要跑過 `check`**。

## 1. 工作流程

1. 建立資料夾，例如 `my-survey/`，放入 `survey.json` 與 `images/`（沒有圖片可以省略 `images/`）。
   也可以用 `python pack_survey.py init my-survey` 產生範本。
2. 依第 3–7 節撰寫 `survey.json`。可參考 `example/survey.json`（涵蓋所有題型、條件與圖片）。
3. 檢查：`python pack_survey.py check my-survey`，修正所有「錯誤」。
4. 打包：`python pack_survey.py pack my-survey -o my-survey.zip`（只會放入 `survey.json` 與被引用的圖片）。
5. 把 `.zip` 交給管理員，在後台問卷列表按「⇪ 匯入問卷（.zip）」上傳；或用 API 上傳（第 9 節）。

## 2. 檔案結構

```
my-survey.zip
├── survey.json          ← 必要，UTF-8 編碼的 JSON
└── images/              ← 選用，survey.json 引用的圖片
    ├── banner.png
    └── plan-a.jpg
```

- `survey.json` 放在 zip 最上層；直接壓縮整個資料夾（變成 `my-survey/survey.json`）也可以，但 zip 內只能有一份 `survey.json`。
- 圖片只接受 **PNG、JPEG、GIF、WebP**（不接受 SVG），單張預設上限 5 MB（伺服器 `UPLOAD_MAX_MB`），整個 zip 預設上限 50 MB（`IMPORT_MAX_MB`）。
- 圖片檔名可自訂（建議英數字），在 JSON 中以 `"images/檔名"` 引用。同一張圖可被多處引用，只會存一份；沒被引用的檔案會被忽略。
- 伺服器會重新編碼圖片（移除 EXIF 等資料）並給予新的識別碼，所以匯出時看到的檔名是一串亂數，這是正常的。

## 3. survey.json 最外層

```json
{
  "format": "rg-survey",
  "version": 1,
  "survey": { ... }
}
```

| 欄位 | 必填 | 說明 |
|---|---|---|
| `format` | ✔ | 固定為 `"rg-survey"` |
| `version` | ✔ | 固定為 `1`（數字） |
| `survey` | ✔ | 問卷內容，見第 4 節 |
| `exported_at`、`generator` | | 匯出時自動產生，匯入時忽略；自己撰寫時可省略 |

**所有層級都不接受未列出的欄位**（例如 `status`、`id`、`visibleIf`），出現時匯入會失敗並指出位置，請勿自創欄位。

## 4. survey（問卷）

| 欄位 | 必填 | 型別／預設 | 說明 |
|---|---|---|---|
| `title` | ✔ | 字串，1–255 字 | 問卷標題 |
| `description` | | 字串，`""` | 問卷說明，顯示在標題下方 |
| `sections` | ✔ | 陣列，至少 1 個 | 區段（分頁），見第 5 節 |
| `response_policy` | | `"multiple"` | `multiple` 可重複填寫；`once` 每個帳號只能填一次；`overwrite` 重填覆蓋上一次 |
| `require_account` | | `false` | `true` 時必須帶帳號才能填（`?account=xxx` 或 HTTP header） |
| `require_login` | | `false` | `true` 時只接受閘道注入的 header 帳號（會同時視為 `require_account`） |
| `submit_message` | | 字串，`""` | 送出後顯示的訊息；空白時顯示預設感謝詞 |
| `start_at`、`end_at` | | `null` | 開放時間，含時區的 ISO 8601，例如 `"2027-01-01T09:00:00+08:00"`；`end_at` 必須晚於 `start_at` |

匯入後狀態一律是草稿，不能在檔案中指定 `status`。

## 5. section（區段／分頁）

每個區段是前台的一頁，依陣列順序顯示。

| 欄位 | 必填 | 說明 |
|---|---|---|
| `questions` | | 題目陣列（見第 6 節），預設 `[]` |
| `key` | | 識別碼，省略時自動產生；只能使用英數字、`_`、`.`、`-`，最多 64 字，整份問卷內（含題目）不可重複 |
| `title` | | 頁面標題，預設 `""`（第一頁通常留空） |
| `description` | | 頁面說明 |
| `visible_if` | | 顯示條件（第 7 節）；條件不成立時整頁跳過 |

## 6. question（題目）

### 6.1 共通欄位

| 欄位 | 必填 | 說明 |
|---|---|---|
| `type` | ✔ | 題型，見 6.2 |
| `title` | ✔（段落除外） | 題目文字；「段落」可省略或留空 |
| `key` | | 識別碼，規則同區段。**被其他題目的條件引用時一定要給**，建議每題都給有意義的英文 key（例如 `used`、`score`） |
| `description` | | 題目說明，顯示在標題下方（保留換行） |
| `required` | | 是否必填，預設 `false`；「段落」一律視為 `false` |
| `options` | 選擇題 ✔ | 選項文字陣列，僅 `radio`、`checkbox`、`dropdown` 使用 |
| `settings` | | 題型設定，見 6.3 |
| `visible_if` | | 顯示條件，見第 7 節 |

### 6.2 題型與答案格式

答案格式決定條件要怎麼寫（第 7 節）。

| `type` | 名稱 | 需要的設定 | 答案格式（條件比較的對象） |
|---|---|---|---|
| `short_text` | 簡答 | 可選 `settings.validation` | 字串 |
| `paragraph` | 詳答（多行文字） | 可選 `settings.validation` | 字串 |
| `radio` | 單選 | `options` | 選中的選項文字；選「其他」時為 `"__other__"` |
| `checkbox` | 多選 | `options` | 選項文字陣列 |
| `dropdown` | 下拉選單 | `options` | 選中的選項文字 |
| `linear_scale` | 線性刻度 | `settings.min`、`settings.max` | 整數 |
| `grid_radio` | 單選方格 | `settings.rows`、`settings.columns` | `{列: 欄}` |
| `grid_checkbox` | 核取方塊格 | `settings.rows`、`settings.columns` | `{列: [欄, ...]}` |
| `date` | 日期 | | `"YYYY-MM-DD"` |
| `time` | 時間 | | `"HH:MM"`（24 小時制） |
| `statement` | 段落（純顯示） | | 沒有答案 |

`statement`（段落）是放在題目之間的說明區塊：只顯示標題（可空白）、說明文字與圖片，不需作答、不編題號、不列入統計與匯出，也**不能被條件引用**，但它本身可以設定 `visible_if`。

### 6.3 settings

只能使用下表的欄位；不適用該題型的設定會被忽略或報錯。

| 欄位 | 適用題型 | 說明 |
|---|---|---|
| `images` | 全部 | 題目圖片路徑陣列，最多 10 張，依序顯示在說明下方，例如 `["images/a.png"]` |
| `option_images` | `radio`、`checkbox` | 選項圖片，`{"選項文字": "images/x.png"}`；鍵必須與 `options` 完全相同 |
| `has_other` | `radio`、`checkbox` | `true` 時多一個可自行填寫的「其他」選項 |
| `min_select`、`max_select` | `checkbox` | 最少／最多選幾項（0 以上的整數） |
| `carry_from` | `radio`、`checkbox`、`dropdown`、`grid_radio`、`grid_checkbox` | 帶入選項：前面某一題（`radio`、`checkbox`、`dropdown`）的 `key`，只顯示該題選了的列或選項，見 6.4 |
| `exclusive_options` | `radio`、`checkbox` | 互斥選項文字陣列，例如 `["以上皆無"]`；填寫者選了其中一個時，其他選項（含「其他」）會停用並取消勾選。多選題答案只能是 `["以上皆無"]`，與其他選項同時出現會被拒絕；選了互斥選項時不受 `min_select` 限制。必須與 `options` 中的文字完全相同 |
| `min` | `linear_scale` | 起點，只能是 `0` 或 `1`，預設 `1` |
| `max` | `linear_scale` | 終點，`2`–`10` 的整數，預設 `5` |
| `min_label`、`max_label` | `linear_scale` | 兩端標籤，例如「很不滿意」、「非常滿意」 |
| `rows` | `grid_radio`、`grid_checkbox` | 列（每列一個小題），至少 1 個、不可重複 |
| `columns` | `grid_radio`、`grid_checkbox` | 欄（每列可選的答案），至少 1 個、不可重複 |
| `validation` | `short_text`、`paragraph` | 回應驗證，見下方 |

`validation` 的格式：

```json
{ "type": "number", "min": 0, "max": 100, "message": "請輸入 0–100 的數字" }
```

| `validation.type` | 用途 | 其他欄位 |
|---|---|---|
| `number` | 數字 | `min`、`max`（數值範圍） |
| `integer` | 整數 | `min`、`max` |
| `length` | 字數 | `min`、`max`（字數範圍） |
| `email` | Email 格式 | |
| `regex` | 正規表示式（整段比對） | `pattern`，例如 `"[A-Z]\\d{9}"`（JSON 中反斜線要寫兩次） |

每種都可以加 `message` 自訂錯誤訊息。

選項規則：選項不可空白、不可重複，不可使用保留字 `__other__`；選項文字就是答案本身，條件與圖片都以完全相同的文字對應（含全形、半形、空白）。

### 6.4 帶入選項 carry_from

後面的題目只針對前面某題選了的項目發問，例如先問「用過哪些功能」，再對用過的功能逐一評分：

```json
{ "key": "used", "type": "checkbox", "title": "請問您使用過以下哪些功能？", "required": true,
  "options": ["匯入", "匯出", "存檔", "刪除", "都沒用過"],
  "settings": { "exclusive_options": ["都沒用過"] } },
{ "key": "rating", "type": "grid_radio", "title": "對這些功能的滿意度", "required": true,
  "settings": { "carry_from": "used", "rows": ["匯入", "匯出", "存檔", "刪除"],
                "columns": ["1", "2", "3", "4", "5"] } },
{ "key": "keep", "type": "grid_radio", "title": "是否需要保留這些功能", "required": true,
  "settings": { "carry_from": "used", "rows": ["匯入", "匯出", "存檔", "刪除"], "columns": ["是", "否"] } }
```

填寫者在 `used` 選了「匯入」、「刪除」時，`rating` 與 `keep` 都只出現「匯入」、「刪除」兩列。

- 方格題篩選 `settings.rows`，單選、多選、下拉選單篩選 `options`；這些文字必須是來源題的選項（完全相同），通常照抄來源題的選項，再去掉「都沒用過」這類互斥選項。
- 來源題必須在這題之前、要有 `key`，題型只能是 `radio`、`checkbox`、`dropdown`；來源題的「其他」不會帶入。
- 來源題一個都沒選、只選了不在清單中的選項，或來源題被條件隱藏時，這題整題不顯示，必填也不生效。
- 需要「每個項目打 1–5 分」時用 `grid_radio`，欄寫 `"1"` 到 `"5"`。
- 條件可以照常引用這題（含方格題的 `row`）；沒顯示的列不會有答案。

## 7. 條件顯示 visible_if

讓題目或區段只在符合條件時顯示，例如「選『是』的人才看到第 2–4 題」。

```json
"visible_if": {
  "logic": "and",
  "conditions": [
    { "question": "used", "operator": "eq", "value": "是" }
  ]
}
```

- `logic`：`"and"`（全部成立）或 `"or"`（任一成立），預設 `and`。
- `conditions`：規則或巢狀群組（群組格式同上，可再包 `logic` 與 `conditions`）。
- 規則欄位：`question`（來源題目的 key）、`operator`、`value`（`answered`／`not_answered` 不需要）、`row`（只用於方格題）。
- 沒有條件時省略 `visible_if` 或設為 `null`。

### 7.1 運算子

| `operator` | 意義 | `value` |
|---|---|---|
| `eq` | 等於；多選題表示「有勾選該選項」 | 單一值 |
| `neq` | 不等於；多選題表示「沒勾選該選項」 | 單一值 |
| `in` | 是其中之一；多選題表示「有勾選任一個」 | 陣列 |
| `contains`、`not_contains` | 文字包含／不包含；多選題同 `eq`／`neq` | 字串 |
| `gt`、`gte`、`lt`、`lte` | 大於、大於等於、小於、小於等於（數值比較，例如線性刻度） | 數字 |
| `answered`、`not_answered` | 有作答／未作答 | 不需要 |

各題型建議使用的運算子：

| 來源題型 | 運算子 | `value` 範例 |
|---|---|---|
| `radio`、`dropdown` | `eq`、`neq`、`in`、`answered`、`not_answered` | `"是"`、`["A", "B"]`、「其他」為 `"__other__"` |
| `checkbox` | `eq`（有勾）、`neq`（沒勾）、`in`（勾了任一）、`answered`、`not_answered` | `"報表"` |
| `linear_scale` | `eq`、`neq`、`gt`、`gte`、`lt`、`lte`、`in`、`answered`、`not_answered` | `2`（數字，不要加引號） |
| `short_text`、`paragraph` | `eq`、`neq`、`contains`、`not_contains`、`gt` 等、`answered`、`not_answered` | `"關鍵字"` |
| `grid_radio`、`grid_checkbox` | 指定 `row` 時：`eq`、`neq`、`in`、`answered`、`not_answered`；不指定 `row` 時只能用 `answered`、`not_answered` | `"row": "速度", "value": "差"` |
| `date`、`time` | `eq`、`neq`、`answered`、`not_answered` | `"2027-01-01"` |

方格題範例（「速度」這一列選了「差」才顯示）：

```json
{ "question": "rate", "row": "速度", "operator": "eq", "value": "差" }
```

### 7.2 規則與語意

- **只能引用前面的題目**（依區段、題目順序），而且被引用的題目必須有 `key`；不能引用自己或後面的題目。
- **不能引用「段落」**（沒有答案）。
- 被隱藏的題目視為未作答，因此不會觸發後續條件（條件可以串接）。
- 被隱藏的題目即使設為必填也不會要求作答，送出時答案也不會保存。
- 除了 `not_answered`，其他運算子在來源題目未作答時都不成立（包含 `neq`）。
- `value` 必須和選項文字完全相同，否則條件永遠不成立；`pack_survey.py check` 會檢查這點（伺服器不會擋）。
- 區段的 `visible_if` 不成立時，整頁（含其中所有題目）都會跳過。

## 8. 完整範例

`example/` 資料夾是一份可直接打包匯入的範例（含 3 張圖片），涵蓋所有題型、題目圖片、選項圖片、區段條件、數值條件與方格列條件。精簡版如下：

```json
{
  "format": "rg-survey",
  "version": 1,
  "survey": {
    "title": "新版介面意見調查",
    "description": "約需 3 分鐘。",
    "response_policy": "once",
    "require_account": true,
    "submit_message": "感謝您的寶貴意見！",
    "sections": [
      {
        "key": "basic",
        "questions": [
          { "type": "statement", "description": "歡迎參與本次調查。\n以下是新版介面的示意圖：",
            "settings": { "images": ["images/banner.png"] } },
          { "key": "used", "type": "radio", "title": "你用過新版介面嗎？", "required": true,
            "options": ["是", "否"] },
          { "key": "why_not", "type": "paragraph", "title": "為什麼還沒使用？",
            "visible_if": { "logic": "and", "conditions": [{ "question": "used", "operator": "eq", "value": "否" }] } },
          { "key": "plan", "type": "radio", "title": "你比較喜歡哪個配色？", "options": ["方案 A", "方案 B"],
            "settings": { "option_images": { "方案 A": "images/plan-a.png", "方案 B": "images/plan-b.png" } } }
        ]
      },
      {
        "key": "detail",
        "title": "使用體驗",
        "visible_if": { "logic": "and", "conditions": [{ "question": "used", "operator": "eq", "value": "是" }] },
        "questions": [
          { "key": "score", "type": "linear_scale", "title": "整體滿意度", "required": true,
            "settings": { "min": 1, "max": 5, "min_label": "很不滿意", "max_label": "非常滿意" } },
          { "key": "low_score", "type": "short_text", "title": "哪裡讓你不滿意？",
            "visible_if": { "logic": "and", "conditions": [{ "question": "score", "operator": "lte", "value": 2 }] } },
          { "key": "rate", "type": "grid_radio", "title": "請評分",
            "settings": { "rows": ["速度", "穩定性"], "columns": ["好", "普通", "差"] } },
          { "key": "slow", "type": "paragraph", "title": "速度哪裡需要改善？",
            "visible_if": { "logic": "and", "conditions": [{ "question": "rate", "row": "速度", "operator": "eq", "value": "差" }] } }
        ]
      }
    ]
  }
}
```

## 9. 打包與上傳

### 9.1 使用 pack_survey.py（建議）

```bash
python pack_survey.py init  my-survey                    # 建立範本
python pack_survey.py check my-survey                    # 檢查資料夾（或 .zip）
python pack_survey.py pack  my-survey -o my-survey.zip   # 檢查通過才打包
```

`check` 會列出所有錯誤與警告（含「第幾區段第幾題」），有錯誤時結束碼為 1。

### 9.2 自行打包

不使用工具時，任何 zip 工具都可以，只要符合第 2 節的結構：

```bash
cd my-survey && zip -r ../my-survey.zip survey.json images
```

```python
import zipfile
with zipfile.ZipFile("my-survey.zip", "w", zipfile.ZIP_DEFLATED) as zf:
    zf.write("my-survey/survey.json", "survey.json")
    zf.write("my-survey/images/banner.png", "images/banner.png")
```

注意：JSON 必須是 UTF-8；zip 不可加密；路徑不可包含 `..` 或以 `/` 開頭。

### 9.3 上傳

- 後台：問卷列表 →「⇪ 匯入問卷（.zip）」，需要「可建立問卷」以上的權限。成功後會直接開啟新問卷的編輯頁。
- API：`POST /api/admin/surveys/import`，`multipart/form-data`，欄位名稱 `file`，需帶後台登入取得的 `Authorization: Bearer <token>`。
  - 成功：`201`，回傳新問卷（含 `id` 與 `imported_images` 圖片數）。
  - 格式或內容有誤：`422`，`detail.errors` 為逐條錯誤訊息（含位置）。
  - 檔案過大：`413`。
- 匯出：`GET /api/admin/surveys/{id}/package`（所有後台帳號皆可），回傳同格式的 `.zip`。

## 10. 常見錯誤與交付前檢查清單

- [ ] `format` 為 `"rg-survey"`、`version` 為數字 `1`。
- [ ] 沒有規格以外的欄位（例如 `status`、`id`、`visibleIf`、`question_type`）。
- [ ] 每個被條件引用的題目都有 `key`，且引用的是**前面**的題目、不是「段落」。
- [ ] 條件 `value` 與選項文字完全相同；線性刻度的 `value` 是數字不是字串；`in` 的 `value` 是陣列。
- [ ] 方格題條件有 `row` 才能比對欄；`row` 必須是 `settings.rows` 之一。
- [ ] 選擇題都有 `options`，且不空白、不重複。
- [ ] `option_images` 只用在 `radio`、`checkbox`，鍵與選項文字一致。
- [ ] 像「以上皆無」、「都沒有印象」這類選項放進 `exclusive_options`，文字與選項一致。
- [ ] `carry_from` 指向前面的選擇題 `key`；方格的 `rows`（或選擇題的 `options`）都是來源題的選項。
- [ ] 每題圖片不超過 10 張，圖片路徑以 `images/` 開頭，檔案確實放在 zip 的 `images/` 內，格式為 PNG、JPEG、GIF 或 WebP。
- [ ] 線性刻度 `min` 為 0 或 1，`max` 為 2–10。
- [ ] 時間欄位含時區，例如 `+08:00`。
- [ ] `python pack_survey.py check` 沒有錯誤。

規格版本：1。伺服器端實作在 `backend/app/package.py`；規則與 `backend/app/logic.py` 一致，修改格式時兩邊與本文件都要一起更新。
