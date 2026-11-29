<div align="center">

<h1>game-studio</h1>

<p><b>一組遊戲開發 skill，讓 Claude Code 和 Codex 像謹慎的開發者一樣做事，而且每一步都拿得出證明。</b></p>

<p><i>依需求安裝的 plugin：game-assets（10 個 skill）、unity-dev（51 個 skill）、godot-dev（28 個 skill）與 unreal-dev（17 個 skill）。</i></p>

<p>
<a href="../plugins/unity-dev/.claude-plugin/plugin.json"><img alt="版本" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FtipoLi5890%2Fgame-studio%2Fmain%2Fplugins%2Funity-dev%2F.claude-plugin%2Fplugin.json&query=%24.version&label=version&color=blue"></a>
<a href="https://github.com/tipoLi5890/game-studio/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/tipoLi5890/game-studio/actions/workflows/ci.yml/badge.svg"></a>
<a href="../LICENSE"><img alt="授權：MIT" src="https://img.shields.io/badge/licence-MIT-green"></a>
<img alt="Unity 6" src="https://img.shields.io/badge/Unity-6-black?logo=unity">
<img alt="Godot 4" src="https://img.shields.io/badge/Godot-4-478cbf?logo=godotengine">
<img alt="Unreal Engine 5" src="https://img.shields.io/badge/Unreal%20Engine-5-313131?logo=unrealengine">
<img alt="支援 Claude Code · Codex" src="https://img.shields.io/badge/works%20with-Claude%20Code%20%C2%B7%20Codex-d97757">
</p>

**繁體中文** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [English](../README.md)

<img src="media/hero.jpg" alt="兩列，每列都是同一個角色走過四個 skill。上列是 2D：一張角色靜態圖、去背成透明的同一個角色、一段跑步循環的連續格，以及在 Unity 場景裡奔跑的 sprite。下列是 3D：另一位快遞員的概念圖、由它生成並依概念圖重新上色的 3D 網格、骨架的關節標記點，以及擺出兩個極端姿勢的綁骨角色" width="100%">

</div>

## 試著這樣問

| 你說 | 接下來會發生什麼 |
|---|---|
| 「跑者的跳躍有時候按了沒反應。」 | `unity-input` 在 `Update` 鎖存每一次按下、在 `FixedUpdate` 只消耗一次，再用一個 journey test 證明按一次正好跳一次 |
| 「哨兵隔著牆也看得到跑者。」 | `unity-game-ai` 用距離、角度和一次視線 cast 組出視野錐；一個 journey 證明要先看見，追擊才會開始 |
| 「第三個拾取物生出來的時候會卡一下。」 | `unity-profiling` 以 90 幀為一個視窗取樣那一刻（中位數、p95、最差值），讀出工作量與 GC 計數器，再比對改動前後 |
| 「把這張跑者的圖做成能在 Unity 裡跑起來的角色。」 | `game-character-pipeline` 先定好品質目標與路線，再把 S0–S13 各階段——多視角圖、3D、綁骨、動作、匯入引擎——交給各自負責的 skill，每一段都有閘門把關 |
| 「幫哨兵綁骨，他穿長大衣。」 | `character-autorig` 走裙裝路線：沿著大衣裡的每條腿找到胯下，把大衣的權重分給臀部和兩條大腿，深蹲時大衣若在兩腿之間撕開，綁骨就判定不通過 |
| 「寫程式之前，先讓我看看這趟送件玩起來是什麼樣子。」 | `unity-game-brief` 依遊戲自己的規則常數做出一段計時的模擬遊玩預覽，每個音效都記錄下來 |
| 「用這張跑者的靜態圖幫我做一段走路循環。」 | `sprite-from-video` 讓影片模型帶著這張靜態圖原地走路，每一格都依模型實際畫出的那種底色去背，靠量測找出循環點，輸出畫布尺寸一致的逐格圖和 `frames.json` |
| 「把這張守衛的圖拆成圖層，在 Unity 裡綁好骨。」 | `comfyui-asset-generation` 把圖拆成每個會動的部位一層，補畫手臂擋住的地方；`unity-2d-animation` 替 PSB 寫入骨頭、網格和權重，不必進 Skinning Editor，長棍和盾牌跟著他的手走 |
| 「幫我裝到 iPhone 上，不要開 Xcode。」 | `unity-ios-build` 跑 headless 建置、過編譯閘門、用你這台 Mac 上現有的簽章資料簽章、以 `devicectl` 安裝，並讀取 App 的 console |
| 「我的 Godot 執行 exit code 是 0——改動到底有沒有生效？」 | `godot-verify` 用 headless 匯入專案，載入每支腳本、每個場景和 shader，把場景跑 N 幀，再依 Godot 的錯誤行和它自己的 sentinel 判定 PASS 或 FAIL，從不看 exit code |
| 「把綁好骨的快遞員放進 Godot，用人形骨架。」 | `godot-rigged-character` 把資產端的骨頭名稱轉成 BoneMap，寫進模型的匯入設定，再用 headless 重新匯入：骨架帶著 Godot 人形骨頭的名稱出來，每次匯入都會檢查 |
| 「我的 Unreal 遊戲裡，客戶端永遠看不到包裹數的變化。」 | `unreal-replication` 不需要引擎就讀標頭檔和原始碼，指出那些靜默失敗的地方：從沒註冊過的複製屬性、不是 `UFUNCTION` 的通知函式、放在沒有任何客戶端擁有的 GameState 上的 Server RPC |
| 「用 headless 跑這支 Unreal 編輯器腳本，告訴我成功了沒。」 | `unreal-editor-python` 在牆鐘逾時之內以無視窗方式執行編輯器，依腳本自己的 sentinel 行和 log 裡的 `Error` 行判定結果，從不只看 exit code |

## Plugin 一覽

依需求安裝；每個 plugin 都能單獨使用。

| Plugin | 涵蓋範圍 | 從這裡開始 | 安裝 |
|---|---|---|---|
| **game-assets**（10 個 skill） | 與引擎無關的美術與角色工作：概念圖與 sprite、從圖片生成 3D、貼圖、綁骨並帶動作的人形角色、從影片解算動作、資產帳本。它把純檔案（FBX、`frames.json`、骨架資料）交給引擎 plugin。 | `game-character-pipeline` | `game-assets@game-studio` |
| **unity-dev**（51 個 skill） | Unity 6，從空專案一路到真機上驗證過的建置：gameplay、UI、2D 與 3D 世界、量產、打磨、出貨、後端。 | `unity-gameplay`、`unity-game-ui`、`unity-live-services` | `unity-dev@game-studio` |
| **godot-dev**（28 個 skill） | Godot 4，從空專案一路到匯出的建置：gameplay、UI、2D 與 3D 世界、`game-assets` 做出的資產、測試、效能分析與匯出，只要 Godot 允許都用 headless 檢查。 | `godot-gameplay`、`godot-ui`、`godot-verify` | `godot-dev@game-studio` |
| **unreal-dev**（17 個 skill） | 從命令列開發 Unreal Engine 5：C++ 反射、模組與建置、headless 的編輯器 Python、log 與設定、自動化測試、打包、用腳本匯入資產，以及 gameplay 框架、輸入、能力與網路複製。只有專案裡設定了編輯器的 MCP 伺服器時才會用到它。 | `unreal-project` | `unreal-dev@game-studio` |

`unreal-dev` 是 Epic 官方 Claude Code 版 Unreal Engine plugin 的補充：官方 plugin 透過編輯器的 MCP 伺服器操作執行中的編輯器，`unreal-dev` 負責寫在檔案裡、能從終端機執行的部分，不重複那些編輯器操作。`unreal-dev` 裡的任何內容都沒有在 Unreal Engine 中編譯或執行過：它依照 [`VERSIONS.md`](../VERSIONS.md) 所列版本線的 Epic 文件寫成，腳本由各自的 selftest 檢查。

網頁遊戲（three.js、Phaser）的 plugin 已在規劃中。

## 安裝

```bash
claude plugin marketplace add tipoLi5890/game-studio
claude plugin install game-assets@game-studio
claude plugin install unity-dev@game-studio
claude plugin install godot-dev@game-studio
claude plugin install unreal-dev@game-studio
```

可以只裝其中一個，也可以任意組合著裝。

**Codex** 讀的是同一棵目錄樹：把它指向 `.agents/plugins/marketplace.json`；只要單一 plugin 的話，就指向 `plugins/<name>/.codex-plugin/plugin.json`。這些都由 Claude 格式的 manifest 生成，所以內容永遠不會分歧。

**或者直接複製** skill 到專案裡：把 `plugins/<name>/skills/*` 複製到 `<project>/.claude/skills/`。

### 從 unity-dev-skills 搬過來

這個 repo 已從 `unity-dev-skills` 改名為 `game-studio`，舊網址會自動轉址。marketplace 現在叫 `game-studio`（原本是 `unity-dev`），原本單一的 plugin 也拆成兩個，所以要自己換一次：

```bash
claude plugin marketplace remove unity-dev
claude plugin marketplace add tipoLi5890/game-studio
claude plugin install game-assets@game-studio   # 資產與角色的 skill
claude plugin install unity-dev@game-studio     # Unity 的 skill
```

移除舊的 `unity-dev` marketplace 時，舊的 `unity-dev@unity-dev` plugin 也會一併解除安裝，上面的安裝指令會取代它；若跳過移除，同樣的 skill 會有兩份。

裝你要用的就好；舊 plugin 的 skill 現在分在這兩個 plugin 裡。

### 需求

- **必要**：Claude Code 或 Codex；一個 Unity 6 專案（用 `unity-dev` 時）；一個 Godot 4 專案，以及腳本用 headless 執行的 Godot 執行檔（用 `godot-dev` 時；標準版，透過 `GODOT_BIN` 或 `--godot` 指定）；一個 Unreal Engine 5 的 C++ 專案（用 `unreal-dev` 時；會啟動引擎的腳本需要引擎本身，透過 `UE_ROOT` 或 `--engine` 指定，靜態檢查兩者都不需要）；執行腳本需要 Python 3.10 以上，讀取圖片或音訊的腳本另需 NumPy 與 Pillow。
- **選用，只有 `game-assets` 需要**：Blender，版本須是你那一版 Auto-Rig Pro 支援的（`character-autorig` 有說明）；Auto-Rig Pro，作者 Artell 的付費 add-on：請在 [Gumroad](https://artell.gumroad.com/l/auto-rig-pro) 或 [Superhive](https://superhivemarket.com/products/auto-rig-pro) 購買正版授權，這也支持它的開發與後續更新；選用的 AI 檔隨授權提供，一份授權限一台裝置；在 GPU 機器上自架的 ComfyUI（或依階段改用雲端 API：fal、Tripo、Meshy、OpenAI，在 `.game-assets/config.toml` 中選擇，見 `comfyui-asset-generation` → `reference/backends.md`）；做 2D 美術用的 `codex` CLI；SciPy，`mesh-texture-paint` 和 `comfyui-asset-generation` 的部件、拆層與場景腳本都需要。
- **選用，影片用**：ffmpeg，凡是要輸出影片的都需要（預覽、reel、由影片做成的 sprite）。
- **選用，裝置用**：iOS 需要一台裝有 Xcode 15 以上的 Mac；Android 需要 Android SDK。

`unity-dev`、`godot-dev` 和 `unreal-dev` 都不需要任何資產管線或影片工具；手機建置只需要該平台本來就要求的東西。

## 實際效果

*其中有些橫跨兩個 plugin：每個箭頭都是一個 skill，下面的〈Skill 一覽〉會註明它屬於哪個 plugin。*

### 寫程式之前先看到遊戲

<div align="center">
<img src="media/preview.gif" alt="俯視角的送件遊戲：跑者沿著三線道路往上跑，撿起包裹、經過一名哨兵，趁一道閘門開著時穿過去，又在下一道閘門關上後撞了上去" width="400">
<p><sub>這趟送件的模擬遊玩預覽，用的是遊戲自己的美術。</sub></p>
</div>

[`unity-game-brief`](../plugins/unity-dev/skills/unity-game-brief/SKILL.md) →
[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md)

每個拾取物和閘門的時機都依遊戲自己的規則常數計算，並記錄成事件，一行程式碼都還沒寫。

### 從一張靜態圖到在 Unity 裡奔跑的 sprite

<div align="center">
<img src="media/sprites.gif" alt="左：跑者在綠幕上的靜態圖。右：同一個跑者的四段透明動畫在棋盤格背景上並排播放：待機、走路、跑步和跳躍" width="800">
<p><sub>一張綠幕上的靜態圖：只用這張圖做出會呼吸的待機動畫，走路、跑步和跳躍則從生成的影片裁切出來。</sub></p>
</div>

<div align="center">
<img src="media/keying.jpg" alt="跑者頭髮與臉部的同一個特寫，用兩種方式去背：一般的綠幕去背留下一圈亮綠色的邊；sprite-from-video 留下乾淨的邊緣" width="640">
<p><sub>一般的綠幕去背會留下一圈綠邊；<code>sprite-from-video</code> 對照模型實際畫出的那種綠色去背，並把溢色清掉。</sub></p>
</div>

<div align="center">
<img src="media/unity.gif" alt="一個 Unity 6 的 2D 場景：跑者 sprite 沿著街道奔跑，跳過三個三角錐、收集包裹，最後跑過一道閘門停下" width="720">
<p><sub>同一批 sprite 放進 Unity 6：跑者跳過每一個三角錐、收集每一個包裹，然後跑過閘門。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`sprite-from-video`](../plugins/game-assets/skills/sprite-from-video/SKILL.md) →
[`unity-2d-sprites`](../plugins/unity-dev/skills/unity-2d-sprites/SKILL.md) →
[`unity-2d-controller`](../plugins/unity-dev/skills/unity-2d-controller/SKILL.md)

### 從灰暗的生成貼圖，到與概念圖一致的貼圖

<div align="center">
<img src="media/texture.gif" alt="四欄轉台：圖生 3D 烘出貼圖的跑者、重新上色後的同一個跑者，接著是烘出貼圖與重新上色的送件背包。重新上色的版本顏色更亮更乾淨，臉、手套、背帶與車縫線等細節也更清楚" width="800">
<p><sub>同樣的網格、同樣的 UV。每組左邊是圖生 3D 烘出的貼圖，右邊是依概念圖重新上色的貼圖。</sub></p>
</div>

<div align="center">
<img src="media/texture-steps.jpg" alt="同一個鏡頭的五格：背面概念圖、未上貼圖的網格、交給模型的渲染圖（已上色的部分顯示顏色，其餘以烘出的貼圖當先驗）、模型重畫的結果，以及投影回貼圖後的網格" width="800">
<p><sub>迴圈中的一步：渲染目前已上色的樣子，讓本地圖像編輯模型依概念圖重畫這個視角，通過閘門後投影回 UV 貼圖，再挑下一個鏡頭。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`mesh-texture-paint`](../plugins/game-assets/skills/mesh-texture-paint/SKILL.md)

圖生 3D 的形狀做得好，顏色卻混濁。這裡保留網格、UV 和烘好的法線與 AO 貼圖，只在你自己的 ComfyUI 上
一個鏡頭一個鏡頭地重畫 base color。每個視角寫進貼圖前都要和渲染圖比對（輪廓、多人拼貼、顏色漂移、
背景泛白），頭部另有近拍，讓臉更清楚。
預設的編輯模型是以 MiniMax H3 為基礎的 P-H3-Image，其授權連同輸出一併排除美國、歐盟、英國與韓國；
在這些地區或全球發售的遊戲，用 `--backend qwen` 改由 Qwen-Image-Edit（Apache-2.0）重畫。

### 從一張圖到會動的綁骨角色

<div align="center">
<img src="media/motion.gif" alt="上：機器生成的角色雙機位影片，正面與側面。下：由這段影片解算出的動作所驅動的角色骨架" width="640">
<p><sub>上：生成的雙機位影片。下：角色的骨架，由從影片解算出的動作驅動。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`mesh-texture-paint`](../plugins/game-assets/skills/mesh-texture-paint/SKILL.md) →
[`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md) →
[`humanoid-motion`](../plugins/game-assets/skills/humanoid-motion/SKILL.md) →
[`unity-rigged-character`](../plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

3D 模型、骨架和動作都在你自己的機器上製作；只有 2D 美術會經過 `codex` CLI。雙機位解算移植自 [anymove](https://github.com/patch-gg/anymove)（Apache-2.0；見 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)）。sprite 片段與動作影片皆由 MiniMax H3 機器生成，依 MiniMax H3 Community License Agreement，在本地以其開放權重執行。

### 跟著奔跑擺動的背包與帽兜

<div align="center">
<img src="media/secondary.gif" alt="快遞跑者的背影，左右並排兩次，依序跑步、換車道、跳躍、停下、轉身。左邊關閉骨鏈：背包、帽兜和頭髮跟身體一起僵硬地移動。右邊開啟骨鏈：背包和帽兜在每次轉向時擺動、落後，停下後再慢慢靜止" width="640">
<p><sub>同一副骨架、同一段動作，在 Unity 中。左：關閉骨鏈。右：開啟彈簧骨鏈。</sub></p>
</div>

<div align="center">
<img src="media/secondary.jpg" alt="跑者開始轉身時的一格，左右並排。左邊關閉骨鏈：背包停在蒙皮時的位置。右邊開啟骨鏈：背包甩向脊椎，落後於轉身" width="640">
<p><sub>轉身的頭幾格：開啟骨鏈時，背包落後於身體。</sub></p>
</div>

[`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md) →
[`unity-rigged-character`](../plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

綁骨步驟為背包、帽兜、頭髮、外套下襬和短褲加上骨鏈（其他角色身上則是腰包、長大衣的下襬或披風），並把每條的硬度與身體的位置寫進 `<name>.secondary.json`。在 Unity 裡一個指令就把它們變成彈簧骨，在任何影格率下都保持長度、不穿進身體。

### 近看也撐得住的臉和手

<div align="center">
<img src="media/parts.jpg" alt="同一個快遞跑者的三個版本左右並排，各有一張全身正面、一張臉部特寫和一張右手特寫。左邊是整個身體一次圖生 3D：臉部糊成一片，頭髮是一大塊，手套裡的手指黏成一塊。中間是同一個身體，頭部另外生成、頭髮拆開：眼睛、鼻子、嘴巴和耳朵更清楚，髮束更細，但手還是黏在一起。右邊連雙手也另外生成、接進袖口，畫上去的眼睛後面放了眼球：橘色露指手套裡有四根分開的手指" width="800">
<p><sub>左：整個身體一次生成。中：頭部另外生成。右：雙手也另外生成，加上會轉動的眼球。</sub></p>
</div>

[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`blender-character-rig`](../plugins/game-assets/skills/blender-character-rig/SKILL.md) →
[`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md)

臉部重要的角色，頭部會依概念圖以自己的比例重繪，當成獨立的部件生成，再裝回全身網格上，比例仍以全身為準。頭髮拆成第三個網格，脖子的接縫藏進衣領並對齊膚色，綁骨步驟再把頭髮綁到頭上。要近看手時，每隻手各自生成、手指之間留空，再接進袖口，綁骨時每根手指都找得到；畫上去的眼睛後面放進眼球，跟著眼骨轉動。做遊戲版時，各部件合併成一個網格、一張貼圖圖集，只要一次繪製呼叫。

### 長大衣和 Q 版身材，走同一套綁骨

<div align="center">
<img src="media/coat.jpg" alt="穿長大衣的哨兵，未上貼圖，做深蹲和高踢腿，各有正面和側面，分成上下兩排。上排：大衣的左右兩半各自跟著自己的大腿，深蹲時兩腿之間裂開，踢腿時被扯開。下排：同樣的姿勢，大衣完整蓋住兩條大腿，下襬跟著抬起的腿走" width="800">
<p><sub>上：大衣像褲子那樣分配權重，在兩腿之間撕開。下：走裙裝路線，大衣保持完整，下襬跟著每條腿走。</sub></p>
</div>

<div align="center">
<img src="media/chibi.jpg" alt="Q 版快遞吉祥物，大頭、戴帽子、連指手套、腰間背著小包：先是上色版，接著是綁骨檢查裡未上貼圖的四個姿勢：雙手高舉、側面深蹲、單膝高抬，以及雙手握起連指手套" width="800">
<p><sub>頭部佔身高三分之一的 Q 版吉祥物：舉手、深蹲、抬膝、握起連指手套，手套整片一起彎。</sub></p>
</div>

[`game-character-pipeline`](../plugins/game-assets/skills/game-character-pipeline/SKILL.md) →
[`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md) →
[`unity-rigged-character`](../plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

身材類型在一開始由人決定。長大衣或裙子走裙裝路線（`--body skirt`）：綁骨會沿著大衣裡的每條腿找到胯下，把大衣的權重分給臀部和兩條大腿，下襬另外加上自己的彈簧骨鏈，大衣若在兩腿之間撕開就判定不通過。Q 版走自己的路線（`--body chibi`），大頭、短脖子、粗四肢各有自己的量測範圍與窗口，門檻不變；連指手套會被當成一整片來讀、一整片來彎。綁骨的每一次改動都要經過一份綁骨考卷評分：已知關節位置的種子身體，加上刻意埋入、每道閘門都必須抓到的錯誤。

### 自己綁好骨的分層 2D 跑者

<div align="center">
<img src="media/layered2d.gif" alt="Unity 裡的兩段畫面。先是 2D 快遞跑者的正面，左邊是全身，右邊是臉部特寫：他在呼吸、眨眼、說話。接著是同一個跑者的側面畫法，沿著一條街奔跑，天空和天際線比店面和馬路捲動得慢，郵筒、垃圾桶、消防栓和三角錐從前景經過，同一個不會連著出現兩次" width="640">
<p><sub>一張正面、一張側面的圖，拆成圖層後在 Unity 綁好骨：正面眨眼和說話，側面在視差街景上奔跑。</sub></p>
</div>

<div align="center">
<img src="media/layered2d.jpg" alt="2D 快遞跑者的六格畫面。正面原圖；同一張圖拆成圖層，疊上骨頭和關節線；接著是綁好骨的角色在 Unity 裡的四個姿勢：舉起一隻手、轉頭、舉起雙手並轉頭蹲下，以及跨步中的側面" width="800">
<p><sub>原圖、它的圖層和骨頭，以及在 Unity 裡擺出原圖沒畫過的姿勢的綁骨角色。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](../plugins/unity-dev/skills/unity-2d-animation/SKILL.md) →
[`unity-2d-rendering`](../plugins/unity-dev/skills/unity-2d-rendering/SKILL.md)

圖在你自己的 ComfyUI 上拆成每個會動的部位一層，手臂和頭髮擋住的地方由 Qwen-Image-Edit 補畫，Unity 再替 PSB 寫入骨頭、網格和權重，不必進 Skinning Editor；街景由 Qwen-Image-Layered 依深度拆層（兩者都是 Apache-2.0），做成視差捲動，道具不會和自己的複本並排。同一套圖層也會輸出成 Live2D Cubism 可直接匯入的 PSD，再由人在 Cubism Editor 裡依 Live2D 自己的授權綁定。臉部由與 Cubism 相同範圍的參數驅動（頭部角度、睜眼、視線、張嘴），內建眨眼、視線跟隨與口型同步，轉頭依 Marigold v2（Apache-2.0）的深度位移；上眼瞼先以網格下壓，再換成畫好的閉眼；保留原姿勢的圖則做成會呼吸、眨眼、說話的立繪，手持的道具會拆成獨立圖層自行擺動。

### 用參數驅動的臉，和會自己待機的立繪

<div align="center">
<img src="media/face2d.gif" alt="Unity 裡並排的四個角色。三個是正面、手臂張開、拆成圖層的角色：穿連帽外套的快遞跑者、戴遮陽帽的網球選手、雙捲馬尾穿荷葉邊洋裝的女孩；各自在呼吸、眨眼、轉動視線、微微轉頭、說話。第四個是保持原本姿勢的網球選手立繪，一手扶著帽簷、一手握著球拍：她在呼吸、眨眼、說話，球拍和馬尾各自擺動" width="774">
<p><sub>三個分層角色和一張立繪，各自只從一張圖做出來，在 Unity 裡由同一組臉部參數驅動。</sub></p>
</div>

<div align="center">
<img src="media/face2d.jpg" alt="上排：同一張臉閉眼過程的五格特寫；前四格是同一隻睜開的眼睛被上眼瞼和睫毛逐步蓋住，第五格是畫好的閉眼。下排：立繪的球拍獨立成一層、網線之間透空，去掉球拍並補畫肩膀的身體，以及兩者疊回去的樣子" width="800">
<p><sub>上：`eyeOpen` 從 1 到 0，眼瞼網格先在睜開的眼睛上壓下來，最後才換成畫好的閉眼。下：切出來的球拍、補畫好的底下，以及兩者合在一起。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](../plugins/unity-dev/skills/unity-2d-animation/SKILL.md)

`FaceDriver2D` 接受與 Cubism 相同範圍的頭部角度、睜眼、視線和張嘴參數，另外有眨眼、注視、待機動作和對嘴。上眼瞼是獨立的一層，一條皮膚加睫毛，由骨頭拉下來蓋住睜開的眼睛，所以眨眼是連續閉合的，只有最後一步換成畫好的圖；睫毛切不出來的角色維持三態互換。眼睛和嘴的圖層只留自己畫出的部分，周圍不再帶一圈皮膚。保持原本姿勢的圖會變成立繪：一片會呼吸、搖擺的網格，眼和嘴的貼片，再加上具名的部件。手上的道具切成獨立圖層、掛在自己的骨頭上，底下補畫完整；手臂或馬尾靠在自己的骨頭上；切不乾淨的部件改在圖內擺動。每一刀都有 gate：圖層疊回去要和原圖一致，部件擺到最大也不能露出自己的殘影。

### 2D 綁骨上的道具和滑板

<div align="center">
<img src="media/guard.gif" alt="Unity 裡側面的 2D 街頭守衛，前手握著長棍，後臂掛著圓盾：他在呼吸、揮棍攻擊，接著豎著長棍奔跑，盾牌在手臂後面保持完整" width="339"> <img src="media/skate.gif" alt="Unity 裡側面的 2D 快遞員，戴帽子、穿連帽外套，踩著滑板：後腳蹬地再踩回板上，接著蹲低做出 ollie，滑板帶著兩隻腳一起升起" width="281">
<p><sub>左：守衛的長棍和盾牌各是獨立圖層，跟著他的手走。右：快遞員的滑板有自己的骨頭，腿部 IK 讓兩隻腳在蹬地和 ollie 時都踩在板上。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](../plugins/unity-dev/skills/unity-2d-animation/SKILL.md)

道具在拆圖時就先命名。拿在手上的道具成為那隻手上的獨立圖層，被手臂擋住的部分依它自己的形狀補完（圓盾用擬合出的橢圓）；踩在雙腳下的滑板有自己的骨頭，兩段式腿部 IK 讓雙腳一直踩在上面。拆圖有閘門把關（道具不能留下缺口、滑板要在兩隻鞋底下），Unity 裡的姿勢也有：腳不能踩空，也不能陷進地面。

## 運作方式

```mermaid
flowchart LR
    A["你的需求"] --> B["SKILL.md<br/>症狀表"]
    B --> C["reference/<br/>只載入需要的部分"]
    C --> D["scripts/ · resources/ · templates/"]
    D --> E{"閘門<br/>exit code + 證據"}
    E -->|未通過| C
    E -->|通過| F["完成，附上證明"]
```

- **從你的描述找到對的方法**。每個 skill 開頭都是一張用白話寫成的症狀表，另有六個「從這裡開始」的 skill 負責分派任何 gameplay（Unity 或 Godot）、Unreal、UI、角色或後端需求。
- **執行的是程式碼，不是建議**。200+ 支 Python 腳本、200+ 個 C# 檔案、40+ 個 GDScript 檔案、40+ 個 C++ 檔案和 130+ 份範本，直接複製進你的專案，不用照著筆記重打。
- **拿得出證明**。每套方法都以一項你看得到的檢查收尾：probe 快照、journey test、重新匯入的 FBX、裝置 log，以及依錯誤行判定的 headless Godot 執行。
- **少佔上下文，各 plugin 自成一體**。`SKILL.md` 只負責分派；深入的內容等情境需要時才載入。skill 之間透過各自的 Scope 段落互相交接，`game-assets` 的每個 skill 則透過自己的 `reference/engine-handoff.md`（一張說明什麼交到哪裡的表）把與引擎無關的檔案交給引擎 plugin。任何 plugin 都不需要其他 plugin，程式碼也不會跨 plugin 呼叫：閘門會擋下。少數綁骨與動作腳本會呼叫同一個 plugin 內相鄰 skill 的腳本，清單見 [`tools/cross-skill-deps.txt`](../tools/cross-skill-deps.txt)，所以那個 plugin 要整個裝。

## Skill 一覽

> [!TIP]
> 不知道從哪裡開始？Unity 的 gameplay 需求用 `unity-gameplay`，Godot 的用 `godot-gameplay`，任何 Unreal 需求用 `unreal-project`，Unity 的 UI 需求用 `unity-game-ui`，要從圖片做出綁骨角色就用 `game-character-pipeline`，任何後端、連線或商業化需求用 `unity-live-services`。

### game-assets

與引擎無關：這些 skill 寫出的檔案（FBX、`frames.json`、骨架與動作資料）交給引擎 plugin。

<details>
<summary><b>量產——AI 資產生成</b>：角色的階段順序、2D 美術、音訊、影片與 3D、綁骨與動作、資產帳本</summary>

| Skill | 什麼時候用 |
|---|---|
| [`game-character-pipeline`](../plugins/game-assets/skills/game-character-pipeline/SKILL.md) | 從一張圖做出綁骨角色，**從這裡開始**：S0–S13 各階段，每一段都有閘門 |
| [`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) | 透過 `codex` 影像模型出 2D 美術，靠一份美術聖經維持風格一致；量測幀序列的角色一致性與動作，並在人審核前先預審每張審查圖 |
| [`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) | 用你自己的 ComfyUI 出音樂、音效、影片、3D 模型與分層 2D 美術，每項各一個 job |
| [`mesh-texture-paint`](../plugins/game-assets/skills/mesh-texture-paint/SKILL.md) | 依概念圖逐一視角重繪生成 3D 模型暗沉的貼圖，網格與 UV 不動；量測網格與概念圖有多接近 |
| [`sprite-from-video`](../plugins/game-assets/skills/sprite-from-video/SKILL.md) | 透過生成影片，把一張角色靜態圖變成透明的 sprite 循環動畫 |
| [`blender-character-rig`](../plugins/game-assets/skills/blender-character-rig/SKILL.md) | `character-autorig` 不適用時在 Blender 裡手工綁骨，再重新匯入 FBX 來證明；切掉生成網格看不見的內層殼，並從展示版重新烘焙出有閘門把關的低面數遊戲網格 |
| [`blender-retarget`](../plugins/game-assets/skills/blender-retarget/SKILL.md) | 把現成的 clip 套到你的 Blender 骨架上，以滑步、抖動與 pop 把關 |
| [`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md) | 用你自己的 Auto-Rig Pro 在本地替人形角色綁骨，長大衣和 Q 版也行，一個指令完成，可重複跑來確認綁骨穩不穩；選用的 AI 偵測會開一個 Blender 視窗 |
| [`humanoid-motion`](../plugins/game-assets/skills/humanoid-motion/SKILL.md) | 把一個動作做成 clip：從雙機位影片直接解算到骨架上 |
| [`art-asset-registry`](../plugins/game-assets/skills/art-asset-registry/SKILL.md) | 哪件生成的資產從哪裡來、哪些已經過期：一份只增不改的帳本 |

</details>

### unity-dev

Unity 6 開發，從第一份企劃書到真機上的建置。

<details>
<summary><b>每個階段——終端機與搜尋</b>：Unity CLI，以及在專案裡找出任何東西</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-cli`](../plugins/unity-dev/skills/unity-cli/SKILL.md) | 從終端機操作 Unity，exit code 會告訴你重試是否合理 |
| [`unity-search`](../plugins/unity-dev/skills/unity-search/SKILL.md) | 「它在哪？誰引用了它？」用一條 Unity Search 查詢回答 |

</details>

<details>
<summary><b>概念</b>：企劃書、第一天的專案設定、gameplay 分派</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-game-brief`](../plugins/unity-dev/skills/unity-game-brief/SKILL.md) | 把一個點子變成一份企劃書、一套定案的視覺風格、一段遊玩預覽、一個可以玩的互動 |
| [`unity-new-project`](../plugins/unity-dev/skills/unity-new-project/SKILL.md) | 第一天就該定下、事後補做代價很高的決策，外加不開 Editor 就能跑的測試 |
| [`unity-gameplay`](../plugins/unity-dev/skills/unity-gameplay/SKILL.md) | 任何 gameplay 需求都**從這裡開始**：它先辨識專案的特徵，再分派工作 |

</details>

<details>
<summary><b>3C 原型</b>：輸入、攝影機、2D 與 3D 控制器、動畫、物理、play harness</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-input`](../plugins/unity-dev/skills/unity-input/SKILL.md) | 會漏掉或連發兩次的跳躍；gameplay 讀取單一輸入 struct |
| [`unity-camera`](../plugins/unity-dev/skills/unity-camera/SKILL.md) | 會抖動、拍到關卡外面或穿牆的攝影機 |
| [`unity-2d-controller`](../plugins/unity-dev/skills/unity-2d-controller/SKILL.md) | 沿斜坡滑下去或黏在牆上的 2D 角色：一個 kinematic motor |
| [`unity-3d-controller`](../plugins/unity-dev/skills/unity-3d-controller/SKILL.md) | `isGrounded` 忽真忽假，或跳躍高度隨幀率改變：一個 3D motor |
| [`unity-animation`](../plugins/unity-dev/skills/unity-animation/SKILL.md) | 卡在某個狀態的 Animator，或自己播出來的攻擊 |
| [`unity-physics-2d`](../plugins/unity-dev/skills/unity-physics-2d/SKILL.md) | 永遠不觸發的 2D 碰撞或 trigger，用 Box2D 自己的術語來診斷 |
| [`unity-physics-3d`](../plugins/unity-dev/skills/unity-physics-3d/SKILL.md) | 永遠不觸發的碰撞或 trigger，或是由遊戲自己積分的球 |
| [`unity-play-harness`](../plugins/unity-dev/skills/unity-play-harness/SKILL.md) | 讓遊戲可以被驅動：一行 probe 快照，以及斷言不變量的 journey test |

</details>

<details>
<summary><b>垂直切片——2D 世界</b>：以資料表示的關卡、網格棋盤、Tile Palette、繪製順序與 2D 光源</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-2d-level`](../plugins/unity-dev/skills/unity-2d-level/SKILL.md) | 以資料表示的 2D 關卡，附種子生成，會檢查每個拾取物都到得了 |
| [`unity-2d-grid`](../plugins/unity-dev/skills/unity-2d-grid/SKILL.md) | 戰棋與方塊解謎的棋盤邏輯，支援方格、等角與六角網格 |
| [`unity-tilemap`](../plugins/unity-dev/skills/unity-tilemap/SKILL.md) | 畫的時候接不起來的 tile：用你的圖集產出 RuleTile，每個網格各一套 palette |
| [`unity-2d-rendering`](../plugins/unity-dev/skills/unity-2d-rendering/SKILL.md) | 前後順序畫錯的 sprite、讓整個畫面變黑的 `Light2D`，或是視差背景 |

</details>

<details>
<summary><b>垂直切片——3D 世界</b>：照尺寸表蓋的 greybox、URP 光照、NavMesh agent</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-3d-level`](../plugins/unity-dev/skills/unity-3d-level/SKILL.md) | 依尺寸表蓋出、再用行走 journey 證明的 3D greybox |
| [`unity-lighting`](../plugins/unity-dev/skills/unity-lighting/SKILL.md) | URP 上烘焙了卻沒變化，或角色在烘焙過的牆邊一片黑 |
| [`unity-navigation`](../plugins/unity-dev/skills/unity-navigation/SKILL.md) | 不肯動或直接穿牆走的 agent：NavMesh、link、transform 歸屬 |

</details>

<details>
<summary><b>垂直切片——系統</b>：門與拾取物、傷害、敵人 AI、場景與存檔</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-interaction`](../plugins/unity-dev/skills/unity-interaction/SKILL.md) | 會閃爍或開兩次的「按 E 開啟」：一個目標、一個提示 |
| [`unity-combat`](../plugins/unity-dev/skills/unity-combat/SKILL.md) | 一次揮擊打中兩次，或子彈直接穿過哨兵：每次只算一次命中 |
| [`unity-game-ai`](../plugins/unity-dev/skills/unity-game-ai/SKILL.md) | 能隔牆看見、或永遠不放棄追擊的敵人：有預算的感知 |
| [`unity-scene-flow`](../plugins/unity-dev/skills/unity-scene-flow/SKILL.md) | 重複的 manager 或損壞的存檔：一個 Boot 場景，加上版本化的原子存檔 |

</details>

<details>
<summary><b>垂直切片——UI</b>：UI 分派與 HUD、uGUI、UI Toolkit</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-game-ui`](../plugins/unity-dev/skills/unity-game-ui/SKILL.md) | 任何 UI 需求都**從這裡開始**：它偵測專案用的是哪套 UI 系統，再分派 |
| [`unity-ui-ugui`](../plugins/unity-dev/skills/unity-ui-ugui/SKILL.md) | 什麼都畫不出來的 Canvas UI：先做六項檢查，再看錨點與 Layout Group |
| [`unity-ui-toolkit`](../plugins/unity-dev/skills/unity-ui-toolkit/SKILL.md) | 靜默失效的 USS 屬性，外加 UXML、flex 版面與資料綁定 |

</details>

<details>
<summary><b>量產——資產</b>：3D 模型、綁骨角色、sprite、音訊、多語言</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-3d-models`](../plugins/unity-dev/skills/unity-3d-models/SKILL.md) | 把 3D 模型帶進遊戲，預算在遊戲攝影機下挑選 |
| [`unity-rigged-character`](../plugins/unity-dev/skills/unity-rigged-character/SKILL.md) | 在 Unity 裡卡在 T-pose 的綁骨 FBX：匯入、Avatar、Animator 與 gameplay rig |
| [`unity-2d-sprites`](../plugins/unity-dev/skills/unity-2d-sprites/SKILL.md) | 用腳本切 sprite sheet，再把逐格做成可播放的 clip |
| [`unity-2d-animation`](../plugins/unity-dev/skills/unity-2d-animation/SKILL.md) | 由 PSB 做出骨骼式 2D 角色，用腳本綁骨，含道具與腿部 IK；在執行期換造型與裝備 |
| [`unity-2d-pixel-perfect`](../plugins/unity-dev/skills/unity-2d-pixel-perfect/SKILL.md) | 畫出來糊掉、攝影機一動就閃爍或出現接縫的像素畫 |
| [`unity-sprite-atlas`](../plugins/unity-dev/skills/unity-sprite-atlas/SKILL.md) | 該共用一次 draw call 的 sprite，用腳本打包成 V2 atlas |
| [`unity-audio`](../plugins/unity-dev/skills/unity-audio/SKILL.md) | 削減音訊的記憶體與 CPU，遊戲聽起來卻不變差；重新匯入前先報告 |
| [`unity-localization`](../plugins/unity-dev/skills/unity-localization/SKILL.md) | 用一種以上的語言出貨，也包括會出錯的地方——CJK 字型管線 |

</details>

<details>
<summary><b>打磨與優化</b>：遊戲手感、URP、遷移、效能分析、場景成本、驗證</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-game-feel`](../plugins/unity-dev/skills/unity-game-feel/SKILL.md) | 沒有打擊感的命中：每個 gameplay 事件一列回饋，附預算 |
| [`unity-render-urp`](../plugins/unity-dev/skills/unity-render-urp/SKILL.md) | 怎麼都不出現的後處理效果，以及出貨前審查過的 Render Graph 功能 |
| [`unity-urp-migration`](../plugins/unity-dev/skills/unity-urp-migration/SKILL.md) | 分五個帶閘門的階段從 Built-in 搬到 URP，或診斷搬到一半的專案 |
| [`unity-profiling`](../plugins/unity-dev/skills/unity-profiling/SKILL.md) | 慢幀或不穩定的幀在做什麼，以可互相比較的 90 幀視窗呈現 |
| [`unity-scene-optimisation`](../plugins/unity-dev/skills/unity-scene-optimisation/SKILL.md) | 計數器點出成本之後的修正，再從同一個計數器讀回結果 |
| [`unity-debug`](../plugins/unity-dev/skills/unity-debug/SKILL.md) | 驗證一個你看不見的改動——前提是先證明 harness 說的是實話 |

</details>

<details>
<summary><b>出貨</b>：真機測試、Android、iOS、Web</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-device-testing`](../plugins/unity-dev/skills/unity-device-testing/SKILL.md) | 在真的手機上驗收：agent 負責驅動，實體的那一步由人來做 |
| [`unity-android-release`](../plugins/unity-dev/skills/unity-android-release/SKILL.md) | 簽好章的 APK 或 AAB，靠讀回產物來證明 |
| [`unity-ios-build`](../plugins/unity-dev/skills/unity-ios-build/SKILL.md) | 不開 Xcode，把 Unity 專案變成在 iPhone 上跑的 App |
| [`unity-web-release`](../plugins/unity-dev/skills/unity-web-release/SKILL.md) | 小到、快到讓人願意等它載完的 WebGL 或 WebGPU 建置 |

</details>

<details>
<summary><b>後端與商業</b>：後端紀律、Gaming Services、內購、廣告、多人連線、語音</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unity-live-services`](../plugins/unity-dev/skills/unity-live-services/SKILL.md) | 後端、連線與商業化的起點：離線路徑、多人連線拓撲、SDK 與商店宣告的接縫 |
| [`unity-ugs`](../plugins/unity-dev/skills/unity-ugs/SKILL.md) | 因為沒有初始化而丟出例外的服務：照正確順序初始化 Gaming Services |
| [`unity-iap`](../plugins/unity-dev/skills/unity-iap/SKILL.md) | 內容給了兩次或一次都沒給：In-App Purchasing v5，逐個呼叫來看 |
| [`unity-ads-levelplay`](../plugins/unity-dev/skills/unity-ads-levelplay/SKILL.md) | 廣告不出來，或建置被廣告依賴弄壞：LevelPlay，init 之前先取得同意 |
| [`unity-multiplayer-services`](../plugins/unity-dev/skills/unity-multiplayer-services/SKILL.md) | 玩家怎麼進到同一場遊戲，從 join code 到 host 遷移 |
| [`unity-vivox`](../plugins/unity-dev/skills/unity-vivox/SKILL.md) | 加入語音成功卻沒人聽得到：Vivox 聊天，從登入到 push-to-talk |

</details>

### godot-dev

Godot 4 開發，從空專案到匯出的建置，只要 Godot 允許，每一步都用 headless 檢查。

<details>
<summary><b>每個階段——終端機、驗證與版本</b>：從終端機操作 Godot、headless 閘門、新引擎裡的舊程式碼</summary>

| Skill | 什麼時候用 |
|---|---|
| [`godot-cli`](../plugins/godot-dev/skills/godot-cli/SKILL.md) | 從終端機操作 Godot：headless 執行、`-s` 腳本，以及從不相信 exit code 的判定 |
| [`godot-verify`](../plugins/godot-dev/skills/godot-verify/SKILL.md) | 用 headless 證明改動有效：載入每支腳本、每個場景和 shader，把場景跑 N 幀，從輸出讀出 PASS 或 FAIL |
| [`godot-version-guard`](../plugins/godot-dev/skills/godot-version-guard/SKILL.md) | Godot 4 專案裡的 Godot 3 程式碼：找出 `yield`、`onready` 和 `KinematicBody2D`，轉換後再對照 API 檢查 |

</details>

<details>
<summary><b>概念</b>：第一天的專案設定、語言、場景檔、gameplay 分派</summary>

| Skill | 什麼時候用 |
|---|---|
| [`godot-new-project`](../plugins/godot-dev/skills/godot-new-project/SKILL.md) | 第一天的設定、輸入對應，以及哪些 `.uid` 與 `.import` 檔該提交，用一次 headless 匯入來檢查 |
| [`godot-gdscript`](../plugins/godot-dev/skills/godot-gdscript/SKILL.md) | 出錯就大聲說出來的 GDScript：靜態型別、警告當錯誤、不會卡住的 signal 與 `await` |
| [`godot-csharp`](../plugins/godot-dev/skills/godot-csharp/SKILL.md) | Godot .NET 版的 C#：solution 結構、signal、匯出屬性、與 GDScript 互相呼叫；以指引的形式寫成（檢查跑的是標準版） |
| [`godot-scene-files`](../plugins/godot-dev/skills/godot-scene-files/SKILL.md) | 把 `.tscn` 和 `.tres` 當文字編輯，不弄壞 id、uid 或實例化的場景；用腳本組出場景 |
| [`godot-gameplay`](../plugins/godot-dev/skills/godot-gameplay/SKILL.md) | 任何 Godot gameplay 需求都**從這裡開始**：它先辨識專案的特徵，再分派工作 |

</details>

<details>
<summary><b>3C 原型</b>：輸入、攝影機、2D 與 3D 控制器、動畫、物理、play harness</summary>

| Skill | 什麼時候用 |
|---|---|
| [`godot-input`](../plugins/godot-dev/skills/godot-input/SKILL.md) | 會漏掉或連發兩次的跳躍：每個物理 tick 只讀一次動作，改鍵會存下來 |
| [`godot-camera`](../plugins/godot-dev/skills/godot-camera/SKILL.md) | 會抖動、拍到關卡外面或穿牆的 Camera2D 或 Camera3D |
| [`godot-2d-controller`](../plugins/godot-dev/skills/godot-2d-controller/SKILL.md) | CharacterBody2D 的平台跳躍或俯視角 motor：土狼時間、跳躍緩衝、斜坡、單向平台 |
| [`godot-3d-controller`](../plugins/godot-dev/skills/godot-3d-controller/SKILL.md) | 斜坡與台階上的 CharacterBody3D：第三人稱、第一人稱、跑道跑酷、點擊移動 |
| [`godot-animation`](../plugins/godot-dev/skills/godot-animation/SKILL.md) | 卡在某個狀態的 AnimationTree，或滑步的腳：狀態機、混合空間、root motion |
| [`godot-physics`](../plugins/godot-dev/skills/godot-physics/SKILL.md) | `body_entered` 永遠不觸發、高速物體穿過去、射線落空，2D 和 3D 都適用 |
| [`godot-play-harness`](../plugins/godot-dev/skills/godot-play-harness/SKILL.md) | 讓遊戲可以被驅動：從某個情境開機、用腳本輸入，每次執行一條時間軸 |

</details>

<details>
<summary><b>垂直切片——世界與流程</b>：圖塊關卡、2D 與 3D 的畫面、場景與存檔</summary>

| Skill | 什麼時候用 |
|---|---|
| [`godot-tilemap`](../plugins/godot-dev/skills/godot-tilemap/SKILL.md) | 由圖塊表或資料做出的 TileMapLayer 關卡：圖集、地形、物理層與導航層 |
| [`godot-2d-rendering`](../plugins/godot-dev/skills/godot-2d-rendering/SKILL.md) | 被畫到別的東西後面的 sprite、2D 光源或 canvas shader，以及要保持清晰的像素畫 |
| [`godot-rendering-3d`](../plugins/godot-dev/skills/godot-rendering-3d/SKILL.md) | 偏暗或扁平的 3D 場景：渲染器、Environment、光源、陰影、GI 與材質 |
| [`godot-scene-flow`](../plugins/godot-dev/skills/godot-scene-flow/SKILL.md) | 切換場景、載入畫面、暫停，以及帶版本號寫進 `user://` 的存檔，都收在一個 autoload 後面 |

</details>

<details>
<summary><b>垂直切片——UI</b>：版面、主題、焦點與語言</summary>

| Skill | 什麼時候用 |
|---|---|
| [`godot-ui`](../plugins/godot-dev/skills/godot-ui/SKILL.md) | 換個視窗大小、換個語言或改用手把就散掉的 HUD 或選單 |

</details>

<details>
<summary><b>量產——資產</b>：3D 模型、綁骨角色、sprite、2D 綁骨、音訊</summary>

| Skill | 什麼時候用 |
|---|---|
| [`godot-3d-models`](../plugins/godot-dev/skills/godot-3d-models/SKILL.md) | 把 glTF 放進遊戲：匯入設定、碰撞與 LOD，並依預算表的一列來稽核 |
| [`godot-rigged-character`](../plugins/godot-dev/skills/godot-rigged-character/SKILL.md) | 把 `game-assets` 綁好骨的 GLB 在匯入時重定向到 Godot 的人形骨架設定，連同動畫片段、道具與彈簧骨 |
| [`godot-2d-sprites`](../plugins/godot-dev/skills/godot-2d-sprites/SKILL.md) | 把 `frames.json` 或一張圖集變成 SpriteFrames 與 AnimatedSprite2D，像素畫保持清晰 |
| [`godot-2d-rig`](../plugins/godot-dev/skills/godot-2d-rig/SKILL.md) | 把分層的 `rig2d.json` 角色變成帶權重部件與 2D IK 的 Skeleton2D 場景 |
| [`godot-audio`](../plugins/godot-dev/skills/godot-audio/SKILL.md) | 沒聲音、延遲或爆音：bus、2D 與 3D 播放器、音樂循環、匯入設定 |

</details>

<details>
<summary><b>打磨與出貨</b>：測試、效能分析、匯出</summary>

| Skill | 什麼時候用 |
|---|---|
| [`godot-testing`](../plugins/godot-dev/skills/godot-testing/SKILL.md) | 不裝外掛、用 headless 跑的 GDScript 單元測試，每個錯誤都對到它的測試，exit code 直接給 CI 用 |
| [`godot-profiling`](../plugins/godot-dev/skills/godot-profiling/SKILL.md) | 用改動前後對照的監視器時間窗，看慢下來的那一幀在做什麼 |
| [`godot-export`](../plugins/godot-dev/skills/godot-export/SKILL.md) | 檢查匯出預設，用 headless 打包並執行一個 `.pck`；桌面、網頁與行動裝置的建置需要匯出範本 |

</details>

### unreal-dev

從命令列開發 Unreal Engine 5：C++、模組與建置、headless 的編輯器執行、測試、打包、資產匯入和 gameplay 系統。

<details>
<summary><b>每個階段——專案、建置與 log</b>：先讀專案，在終端機裡編譯，用 headless 執行編輯器，讀它寫下的東西</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unreal-project`](../plugins/unreal-dev/skills/unreal-project/SKILL.md) | 任何 Unreal 需求都**從這裡開始**：讀 `.uproject`、引擎、模組、plugin 和目標，從檔案裡發現編輯器的 MCP，再分派工作 |
| [`unreal-mcp`](../plugins/unreal-dev/skills/unreal-mcp/SKILL.md) | 專案旁邊設定了編輯器的 MCP：選 MCP 還是命令列，第一次呼叫只讀不寫，每次 MCP 修改都用建置、測試和 log 檢查 |
| [`unreal-compile-loop`](../plugins/unreal-dev/skills/unreal-compile-loop/SKILL.md) | 在終端機裡帶逾時建置 C++，從建置工具的輸出讀出第一個真正的錯誤；Live Coding，或關掉編輯器重新建置 |
| [`unreal-editor-python`](../plugins/unreal-dev/skills/unreal-editor-python/SKILL.md) | 把編輯器當成命令列工具：帶逾時用 headless 執行 Python 腳本和 commandlet，依 sentinel 行和 log 判定 |
| [`unreal-config-logs`](../plugins/unreal-dev/skills/unreal-config-logs/SKILL.md) | 執行前對 ini 的層疊和主控台變數做 lint 並追蹤，執行後掃描 log 和當機資料夾 |

</details>

<details>
<summary><b>概念——C++ 與程式碼模型</b>：反射、模組與目標、C++ 和 Blueprint 的分界</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unreal-cpp-reflection`](../plugins/unreal-dev/skills/unreal-cpp-reflection/SKILL.md) | `UCLASS`、`UPROPERTY`、`UFUNCTION` 及其指定子，物件建立與垃圾回收，附帶標頭檔 lint |
| [`unreal-modules-build`](../plugins/unreal-dev/skills/unreal-modules-build/SKILL.md) | 建置之前把 Build.cs、Target.cs 和 `.uplugin` 當作文字檢查；把無法解析的外部符號追到缺少的模組 |
| [`unreal-blueprint-boundary`](../plugins/unreal-dev/skills/unreal-blueprint-boundary/SKILL.md) | C++ 負責什麼、Blueprint 子類別調整什麼：原生事件與可實作事件、資料資產、軟參照 |

</details>

<details>
<summary><b>Gameplay</b>：框架類別、輸入、能力、網路複製</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unreal-gameplay-framework`](../plugins/unreal-dev/skills/unreal-gameplay-framework/SKILL.md) | GameMode、GameState、PlayerController、PlayerState、Character 和子系統：每份狀態放在哪裡，生成流程 |
| [`unreal-enhanced-input`](../plugins/unreal-dev/skills/unreal-enhanced-input/SKILL.md) | Input Action、Mapping Context 和 C++ 綁定，以及按了沒反應的鍵 |
| [`unreal-gas`](../plugins/unreal-dev/skills/unreal-gas/SKILL.md) | Gameplay Ability System：元件的 owner 與 avatar、屬性集、能力、效果和標籤 |
| [`unreal-replication`](../plugins/unreal-dev/skills/unreal-replication/SKILL.md) | 複製屬性、RPC 與所有權、相關性與 Iris，附帶找出靜默失敗的 lint |

</details>

<details>
<summary><b>量產——資產與動畫</b>：腳本匯入、綁骨角色、動畫實例</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unreal-asset-import`](../plugins/unreal-dev/skills/unreal-asset-import/SKILL.md) | 用編輯器腳本匯入網格、貼圖和動畫，依據一份先對照預算列檢查過的匯入計畫 |
| [`unreal-rigged-character`](../plugins/unreal-dev/skills/unreal-rigged-character/SKILL.md) | 把 `game-assets` 的綁骨人形放到同一副骨架上：由角色對應產生 IK Rig 鏈、IK Retargeter、批次重定向、道具插槽 |
| [`unreal-animation`](../plugins/unreal-dev/skills/unreal-animation/SKILL.md) | Animation Blueprint 底下用 C++ 寫的動畫實例：Montage、通知與通知狀態、根運動 |

</details>

<details>
<summary><b>打磨與出貨</b>：自動化測試、打包</summary>

| Skill | 什麼時候用 |
|---|---|
| [`unreal-automation-tests`](../plugins/unreal-dev/skills/unreal-automation-tests/SKILL.md) | 在命令列執行自動化測試與 spec，把 JSON 報告當作判定結果來讀 |
| [`unreal-packaging`](../plugins/unreal-dev/skills/unreal-packaging/SKILL.md) | 帶逾時執行 `RunUAT BuildCookRun`：建置、烘焙、暫存和打包，依 log 和它寫出的產出判定 |

</details>

## 參與貢獻

工具、檢查與 repo 規則：[.github/CONTRIBUTING.md](CONTRIBUTING.md)。每個版本包含什麼：[CHANGELOG.md](../CHANGELOG.md)。

## 授權

MIT——見 [LICENSE](../LICENSE)。移植自其他專案的程式碼保留原本的授權：[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)。
