<div align="center">

<h1>game-studio</h1>

<p><b>Claude Code と Codex に慎重な開発者のように仕事をさせ、その一歩一歩を証明させるゲーム開発の skill 集。</b></p>

<p><i>必要なものを選んで入れる plugin に分けています：game-assets（10 の skill）、unity-dev（51 の skill）、godot-dev（28 の skill）、unreal-dev（17 の skill）。</i></p>

<p>
<a href="../plugins/unity-dev/.claude-plugin/plugin.json"><img alt="バージョン" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FtipoLi5890%2Fgame-studio%2Fmain%2Fplugins%2Funity-dev%2F.claude-plugin%2Fplugin.json&query=%24.version&label=version&color=blue"></a>
<a href="https://github.com/tipoLi5890/game-studio/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/tipoLi5890/game-studio/actions/workflows/ci.yml/badge.svg"></a>
<a href="../LICENSE"><img alt="ライセンス：MIT" src="https://img.shields.io/badge/licence-MIT-green"></a>
<img alt="Unity 6" src="https://img.shields.io/badge/Unity-6-black?logo=unity">
<img alt="Godot 4" src="https://img.shields.io/badge/Godot-4-478cbf?logo=godotengine">
<img alt="Unreal Engine 5" src="https://img.shields.io/badge/Unreal%20Engine-5-313131?logo=unrealengine">
<img alt="Claude Code · Codex 対応" src="https://img.shields.io/badge/works%20with-Claude%20Code%20%C2%B7%20Codex-d97757">
</p>

[繁體中文](README.zh-TW.md) · [简体中文](README.zh-CN.md) · **日本語** · [English](../README.md)

<img src="media/hero.jpg" alt="二段構成で、どちらの段も一体のキャラクターが四つの skill を通っていく様子。上段は 2D：キャラクターの静止画、同じキャラクターを透過に抜いたもの、走りループのコマを並べた帯、Unity のシーンで走るスプライト。下段は 3D：別の配達員のコンセプト画、そこから生成しコンセプト画に合わせて塗り直した 3D メッシュ、リグの関節マーカー、二つの極端なポーズを取るリグ付きキャラクター" width="100%">

</div>

## こんなふうに頼めます

| 依頼 | 何が起きるか |
|---|---|
| 「ランナーのジャンプが、押しても出ないことがある」 | `unity-input` が押下を `Update` でラッチして `FixedUpdate` で一度だけ消費し、一回押せば一回跳ぶことを journey test で証明します |
| 「見張りが壁越しにランナーを見つけてくる」 | `unity-game-ai` が距離・角度・一回の視線キャストから視界コーンを作り、視認してから初めて追跡が始まることを journey で証明します |
| 「3 個目のピックアップが出るときにカクつく」 | `unity-profiling` がその瞬間を 90 フレームの窓（中央値、p95、最悪値）でサンプリングし、処理量と GC のカウンターを読んで前後を比べます |
| 「このランナーの絵を、Unity で走るキャラクターにして」 | `game-character-pipeline` がまず品質目標とルートを決め、S0–S13 の各工程（ビュー、3D、リグ、モーション、エンジンへのインポート）を、それぞれを担当する skill へゲート付きで渡します |
| 「歩哨をリグにして。ロングコートを着ている」 | `character-autorig` がスカートルートを通ります。コートの中の脚を一本ずつ股までたどり、コートのウェイトを腰と両方の太ももに分け、しゃがんで脚の間が裂ければリグを不合格にします |
| 「コードを書く前に、クーリエランを見せて」 | `unity-game-brief` がゲーム自身のルール定数から時間軸どおりに進む模擬ゲームプレイのプレビューを作り、鳴った音をすべて記録します |
| 「このランナーの静止画から、歩きのループを作って」 | `sprite-from-video` が動画モデルで静止画をその場で歩かせ、モデルが実際に塗ったキー色に合わせて全フレームを抜き、ループを計測で見つけて、同じキャンバスサイズのフレームと `frames.json` を書き出します |
| 「この警備員の絵をレイヤーに分けて、Unity でリグにして」 | `comfyui-asset-generation` が動く部位ごとに一枚のレイヤーに切り分け、腕に隠れた部分を描き足します。`unity-2d-animation` が Skinning Editor なしで PSB にボーン、メッシュ、ウェイトを書き込み、棒と盾は手についていきます |
| 「Xcode は開かずに、iPhone に入れて」 | `unity-ios-build` がヘッドレスビルドとコンパイルゲートを実行し、Mac にあるもので署名して `devicectl` でインストールし、アプリのコンソールを読みます |
| 「Godot の実行は 0 で終わった。変更は本当に動いている？」 | `godot-verify` がプロジェクトをヘッドレスでインポートし、すべてのスクリプト・シーン・シェーダーを読み込み、シーンを N フレーム動かして、終了コードではなく Godot のエラー行と自分の sentinel から PASS か FAIL を読みます |
| 「リグ付きの配達員を、ヒューマノイドの骨格で Godot に入れて」 | `godot-rigged-character` がアセット側のボーン名を BoneMap にしてモデルのインポート設定に書き込み、ヘッドレスで再インポートします。骨格は Godot のヒューマノイドのボーン名で出てきて、インポートのたびに確かめられます |
| 「Unreal のゲームで、荷物の数の変化がクライアントに一度も届かない」 | `unreal-replication` がエンジンなしでヘッダーとソースを読み、黙って失敗する箇所を名指しします：登録されていないレプリケートプロパティ、`UFUNCTION` でない通知関数、どのクライアントも所有しないゲームステート上の Server RPC |
| 「この Unreal のエディタスクリプトをヘッドレスで実行して、うまくいったか教えて」 | `unreal-editor-python` がウィンドウなしのエディタを実時間のタイムアウト付きで動かし、終了コードだけではなく、スクリプト自身の sentinel 行とログの `Error` 行から判定を読みます |

## Plugin 一覧

必要なものだけを入れてください。各 plugin は単独で動きます。

| Plugin | 扱う範囲 | まずここから | インストール |
|---|---|---|---|
| **game-assets**（10 の skill） | エンジンに依存しないアートとキャラクターの作業：コンセプトアートとスプライト、画像からの 3D、テクスチャ、リグとモーションの付いた人型、動画からのモーション、アセット台帳。素のファイル（FBX、`frames.json`、リグのデータ）をエンジン plugin に渡します。 | `game-character-pipeline` | `game-assets@game-studio` |
| **unity-dev**（51 の skill） | Unity 6。空のプロジェクトから実機で検証したビルドまで：ゲームプレイ、UI、2D と 3D のワールド、量産、仕上げ、出荷、バックエンド。 | `unity-gameplay`、`unity-game-ui`、`unity-live-services` | `unity-dev@game-studio` |
| **godot-dev**（28 の skill） | Godot 4。空のプロジェクトからエクスポートしたビルドまで：ゲームプレイ、UI、2D と 3D のワールド、`game-assets` が作るアセット、テスト、プロファイリング、エクスポート。Godot が許す範囲でヘッドレスに確かめます。 | `godot-gameplay`、`godot-ui`、`godot-verify` | `godot-dev@game-studio` |
| **unreal-dev**（17 の skill） | Unreal Engine 5 をコマンドラインから：C++ のリフレクション、モジュールとビルド、ヘッドレスのエディタ Python、ログと設定、オートメーションテスト、パッケージング、スクリプトによるアセットのインポート、ゲームプレイフレームワーク・入力・アビリティ・レプリケーション。エディタの MCP サーバーは、プロジェクトに設定されているときだけ使います。 | `unreal-project` | `unreal-dev@game-studio` |

`unreal-dev` は、エディタの MCP サーバーを通じて起動中のエディタを操作する、Epic 公式の Claude Code 向け Unreal Engine plugin を補うものです。`unreal-dev` が扱うのはファイルに書かれ、ターミナルから動くもので、そのエディタ操作は繰り返しません。`unreal-dev` の中身は、どれも Unreal Engine でコンパイルも実行もされていません。[`VERSIONS.md`](../VERSIONS.md) にあるラインの Epic のドキュメントに沿って書かれ、スクリプトはそれぞれのセルフテストで確かめています。

Web ゲーム（three.js、Phaser）向けの plugin を予定しています。

## インストール

```bash
claude plugin marketplace add tipoLi5890/game-studio
claude plugin install game-assets@game-studio
claude plugin install unity-dev@game-studio
claude plugin install godot-dev@game-studio
claude plugin install unreal-dev@game-studio
```

どれか一つだけでも、いくつ組み合わせても入れられます。

**Codex** も同じツリーを読みます。`.agents/plugins/marketplace.json` を指定するか、plugin を一つだけ使うなら `plugins/<name>/.codex-plugin/plugin.json` を指定してください。どちらも Claude 形式のマニフェストから生成されるので、内容が食い違うことはありません。

**コピーして使う**こともできます。skill をプロジェクトへ直接入れるには、`plugins/<name>/skills/*` を `<project>/.claude/skills/` へコピーしてください。

### unity-dev-skills から移る

リポジトリは `unity-dev-skills` から `game-studio` に改名され、古い URL は転送されます。marketplace は `game-studio`（以前は `unity-dev`）になり、一つだった plugin は二つに分かれたので、手で入れ替えてください。

```bash
claude plugin marketplace remove unity-dev
claude plugin marketplace add tipoLi5890/game-studio
claude plugin install game-assets@game-studio   # アセットとキャラクターの skill
claude plugin install unity-dev@game-studio     # Unity の skill
```

古い `unity-dev` marketplace を削除すると、古い `unity-dev@unity-dev` plugin も一緒にアンインストールされ、上のインストールがその代わりになります。削除を省くと、同じ skill が二つ入ります。

使いたい plugin を入れてください。以前の plugin の skill は、この二つに分かれて入っています。

### 必要なもの

- **必須**：Claude Code または Codex、Unity 6 のプロジェクト（`unity-dev` を使うとき）、Godot 4 のプロジェクトと、スクリプトがヘッドレスで動かす Godot の実行ファイル（`godot-dev` を使うとき。標準ビルドを `GODOT_BIN` か `--godot` で指定）、Unreal Engine 5 の C++ プロジェクト（`unreal-dev` を使うとき。エンジンを起動するスクリプトにはエンジン本体が要り、`UE_ROOT` か `--engine` で指定します。静的なチェックにはどちらも要りません）、スクリプト用の Python 3.10 以降（画像や音声を読むスクリプトには NumPy と Pillow も）。
- **任意**（`game-assets` のみ）：お使いの Auto-Rig Pro のリリースが対応するバージョンの Blender（詳しくは `character-autorig`）、Auto-Rig Pro（Artell による有料アドオンです。正規ライセンスを [Gumroad](https://artell.gumroad.com/l/auto-rig-pro) または [Superhive](https://superhivemarket.com/products/auto-rig-pro) でお求めください。開発とアップデートの支えになります。オプションの AI ファイルはライセンスに含まれ、1 ライセンスにつき 1 台で使えます）、GPU マシン上のセルフホスト ComfyUI（または段階ごとにクラウド API：fal、Tripo、Meshy、OpenAI。`.game-assets/config.toml` で選びます。`comfyui-asset-generation` → `reference/backends.md`）、2D アート用の `codex` CLI、`mesh-texture-paint` と `comfyui-asset-generation` のパーツ、レイヤー、シーンのスクリプト用の SciPy。
- **任意**（動画）：動画を書き出すもの（プレビュー、リール、動画からのスプライト）には ffmpeg。
- **任意**（デバイス）：iOS には Xcode 15 以降を入れた Mac、Android には Android SDK。

`unity-dev`、`godot-dev`、`unreal-dev` のどれにも、アセットパイプラインや動画のツールは要りません。スマートフォン向けのビルドに要るのは、そのプラットフォームがもともと求めるものだけです。

## 実際の動き

*この中には二つの plugin にまたがるものがあります。矢印はそれぞれ skill の名前で、どの plugin のものかは下の「Skill 一覧」に書いてあります。*

### コードを書く前にゲームを見る

<div align="center">
<img src="media/preview.gif" alt="真上から見たクーリエラン：ランナーが三車線の道を駆け上がり、荷物を拾い、見張りの横を抜け、開いているうちにゲートを一つくぐり、次のゲートには閉じたあとでぶつかる" width="400">
<p><sub>クーリエランの模擬ゲームプレイのプレビュー。ゲーム自身のアートで描いています。</sub></p>
</div>

[`unity-game-brief`](../plugins/unity-dev/skills/unity-game-brief/SKILL.md) →
[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md)

コードを書く前の段階で、ピックアップとゲートはすべてゲーム自身のルール定数からタイミングが決まり、イベントとして記録されます。

### 一枚の静止画から、Unity で走るスプライトへ

<div align="center">
<img src="media/sprites.gif" alt="左：グリーンバックの上のランナーの静止画。右：同じランナーの透過アニメーション四つ（アイドル、歩き、走り、ジャンプ）がチェッカーボードの上で並んで再生される" width="800">
<p><sub>グリーンバックの静止画一枚から。呼吸するアイドルは静止画だけで作り、歩き・走り・ジャンプは生成した動画から切り出しています。</sub></p>
</div>

<div align="center">
<img src="media/keying.jpg" alt="ランナーの髪と顔の同じクローズアップを二通りに抜いたもの：単純なグリーンキーでは明るい緑の縁が残り、sprite-from-video ではきれいなエッジになる" width="640">
<p><sub>単純なグリーンキーでは緑の縁が残ります。<code>sprite-from-video</code> はモデルが実際に塗った緑に合わせて抜き、色かぶりを取り除きます。</sub></p>
</div>

<div align="center">
<img src="media/unity.gif" alt="Unity 6 の 2D シーン：ランナーのスプライトが通りを走り、三つのカラーコーンを跳び越え、荷物を集め、ゲートを走り抜けて止まる" width="720">
<p><sub>同じスプライトを Unity 6 で。ランナーはコーンをすべて跳び越え、荷物をすべて集め、ゲートを走り抜けます。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`sprite-from-video`](../plugins/game-assets/skills/sprite-from-video/SKILL.md) →
[`unity-2d-sprites`](../plugins/unity-dev/skills/unity-2d-sprites/SKILL.md) →
[`unity-2d-controller`](../plugins/unity-dev/skills/unity-2d-controller/SKILL.md)

### くすんだ生成テクスチャから、コンセプト通りのテクスチャへ

<div align="center">
<img src="media/texture.gif" alt="四列のターンテーブル：画像から 3D で焼いたテクスチャのランナー、塗り直した同じランナー、続いて焼いたテクスチャと塗り直したクーリエのリュック。塗り直した方は色が明るく澄み、顔、グローブ、ストラップと縫い目などの細部もはっきりしている" width="800">
<p><sub>同じメッシュ、同じ UV。各組の左が画像から 3D で焼いたテクスチャ、右がコンセプト画から塗り直したテクスチャ。</sub></p>
</div>

<div align="center">
<img src="media/texture-steps.jpg" alt="一つのカメラの五コマ：背面のコンセプト画、テクスチャのないメッシュ、モデルに渡すレンダー（塗った部分は色付き、残りは焼いたテクスチャを事前情報として表示）、モデルが塗り直した結果、テクスチャに投影したあとのメッシュ" width="800">
<p><sub>ループの一歩：ここまで塗った状態をレンダーし、ローカルの画像編集モデルがコンセプト画に合わせてその視点を塗り直し、ゲートを通ったものを UV テクスチャに投影して、次のカメラを選ぶ。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`mesh-texture-paint`](../plugins/game-assets/skills/mesh-texture-paint/SKILL.md)

画像から 3D は形はよくても色が濁る。ここではメッシュ、UV、焼いた法線と AO マップはそのままに、
ベースカラーだけを自分の ComfyUI でカメラ一つずつ塗り直す。各視点はテクスチャに書き込む前にレンダーと
照合し（輪郭、複数体のコラージュ、色ずれ、白っぽい背景）、頭部は寄りのパスで顔をくっきりさせる。
既定の編集モデルは MiniMax H3 ベースの P-H3-Image で、そのライセンスは米国、EU、英国、韓国を出力ごと除外する。
これらの地域や全世界で販売するゲームでは `--backend qwen` で Qwen-Image-Edit（Apache-2.0）を使う。

### 一枚の絵から、動くリグ付きキャラクターへ

<div align="center">
<img src="media/motion.gif" alt="上：機械生成したキャラクターの二台カメラ動画（正面と側面）。下：その動画から推定したモーションで動くキャラクターのリグ" width="640">
<p><sub>上：生成した二台カメラの動画。下：そこから推定したモーションで動くキャラクターのリグ。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`mesh-texture-paint`](../plugins/game-assets/skills/mesh-texture-paint/SKILL.md) →
[`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md) →
[`humanoid-motion`](../plugins/game-assets/skills/humanoid-motion/SKILL.md) →
[`unity-rigged-character`](../plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

3D モデル、リグ、モーションは自分のマシンで作ります。`codex` CLI を通るのは 2D アートだけです。二台カメラからのモーション推定は [anymove](https://github.com/patch-gg/anymove)（Apache-2.0、[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) を参照）から移植したものです。スプライトのクリップとモーションの動画は MiniMax H3 で機械生成したもので、オープンウェイトを MiniMax H3 Community License Agreement のもとローカルで実行しています。

### 走りについて揺れるバッグとフード

<div align="center">
<img src="media/secondary.gif" alt="配達ランナーの後ろ姿を左右に二つ並べ、走る、レーン変更、ジャンプ、停止、振り向きの順に動かしたもの。左はチェーンなし：バッグ、フード、髪が体と一緒に固まって動く。右はチェーンあり：バッグとフードが向きを変えるたびに揺れて遅れ、停止のあと落ち着く" width="640">
<p><sub>同じリグ、同じモーションを Unity で。左：チェーンなし。右：スプリングチェーンあり。</sub></p>
</div>

<div align="center">
<img src="media/secondary.jpg" alt="ランナーが振り向き始めた一コマを左右に並べたもの。左はチェーンなし：バッグはスキニングした位置のまま。右はチェーンあり：バッグが背骨の方へ振れ、振り向きに遅れている" width="640">
<p><sub>振り向きの最初の数コマ：チェーンありではバッグが体に遅れてついてくる。</sub></p>
</div>

[`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md) →
[`unity-rigged-character`](../plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

リグの工程でバッグ、フード、髪、上着の裾、ショートパンツ（ほかのキャラクターでは腰のバッグ、ロングコートの裾、マント）にボーンチェーンを加え、それぞれの硬さと体の位置を `<name>.secondary.json` に書き出します。Unity ではコマンド一つでスプリングボーンになり、どのフレームレートでも長さを保ち、体にめり込みません。

### 寄っても崩れない顔と手

<div align="center">
<img src="media/parts.jpg" alt="同じ配達ランナーを三つ左右に並べ、それぞれ全身の正面、顔のアップ、右手のアップを示したもの。左は全身を一回の画像から 3D で作ったもの：顔はぼやけ、髪は一つの重い塊で、手袋の指はひと塊にくっついている。中央は同じ体に頭だけ別に生成し、髪を切り分けたもの：目、鼻、口、耳がくっきりし、髪の束も細いが、手はくっついたまま。右は両手も別に生成して袖口に差し込み、描かれた目の奥に眼球を入れたもの：オレンジの指なし手袋から四本の指が離れて出ている" width="800">
<p><sub>左：全身を一回で生成。中央：頭だけ別に生成。右：両手も別に生成し、動く眼球を入れたもの。</sub></p>
</div>

[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`blender-character-rig`](../plugins/game-assets/skills/blender-character-rig/SKILL.md) →
[`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md)

顔が大事なキャラクターでは、頭をコンセプトから頭の大きさで描き直して別の部品として生成し、全身のメッシュに戻すので、比率は全身のままです。髪は三つ目のメッシュとして切り分け、首の継ぎ目は襟の中に隠して肌の色を合わせ、リグの工程で髪を頭に結び付けます。手を近くで見せるときは、両手をそれぞれ指の間をあけて生成し、袖口に差し込むので、リグがすべての指を見つけます。描かれた目の奥には眼球を入れ、目のボーンで回します。ゲーム用には部品を一つのメッシュと一枚のテクスチャアトラスにまとめ、描画は一回で済みます。

### ロングコートとちびキャラも、同じリグで

<div align="center">
<img src="media/coat.jpg" alt="ロングコートの歩哨、テクスチャなし。深いしゃがみと高い蹴り上げを正面と横から、上下二段で並べたもの。上段：コートの左右がそれぞれ自分の太ももについていき、しゃがむと脚の間で開き、蹴ると引き裂かれる。下段：同じポーズで、コートは両方の太ももを覆ったままつながり、裾が上げた脚についていく" width="800">
<p><sub>上：ズボンのようにウェイトを付けたコートは太ももの間で裂ける。下：スカートルートではコートがつながったまま、裾がそれぞれの脚についていく。</sub></p>
</div>

<div align="center">
<img src="media/chibi.jpg" alt="頭の大きなちびキャラの配達マスコット。帽子、ミトンの手袋、腰のポーチ。まず彩色版、続いてリグ検査のテクスチャなしの四つのポーズ：両腕を上げる、横から見た深いしゃがみ、片膝を高く上げる、両方のミトンを握る" width="800">
<p><sub>頭が身長の三分の一あるちびマスコット：腕を上げ、深くしゃがみ、膝を上げ、ミトンを握る。ミトンはひとかたまりで曲がります。</sub></p>
</div>

[`game-character-pipeline`](../plugins/game-assets/skills/game-character-pipeline/SKILL.md) →
[`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md) →
[`unity-rigged-character`](../plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

体型は最初に人が選びます。ロングコートやスカートはスカートルート（`--body skirt`）を通り、リグはコートの中の脚を一本ずつ股までたどり、コートのウェイトを腰と両方の太ももに分け、裾には専用のスプリングチェーンを付け、脚の間でコートが裂ければ不合格にします。ちびキャラは専用のルート（`--body chibi`）で、大きな頭、短い首、太い手足に合わせた範囲とウィンドウを使い、上限は変えません。ミトンはひとかたまりとして読み、ひとかたまりで曲げます。リグへの変更はすべてリグ試験で採点します：関節の位置が分かっているシード付きの体と、各ゲートが必ず捕まえるべき仕込んだ欠陥です。

### 自分でリグが付く、レイヤー分けした 2D ランナー

<div align="center">
<img src="media/layered2d.gif" alt="Unity の二つの場面。まず 2D の配達ランナーを正面から、左に全身、右に顔のアップ：呼吸し、まばたきし、しゃべる。次に同じランナーを横から描いたものが通りを走り、空とスカイラインは店先と道路より遅くスクロールし、郵便ポスト、ごみ箱、消火栓、カラーコーンが手前を通り過ぎる（同じものが続けて出ることはない）" width="640">
<p><sub>正面と横の絵を一枚ずつ、レイヤーに分けて Unity でリグを付けたもの：正面でまばたきとおしゃべり、横で視差スクロールする通りを走る。</sub></p>
</div>

<div align="center">
<img src="media/layered2d.jpg" alt="2D の配達ランナーの六つのパネル。正面の絵；同じ絵をレイヤーに分け、ボーンと関節の線を重ねたもの；続いてリグを付けたキャラクターの Unity での四つのポーズ：片腕を上げる、頭を振り向ける、両腕を上げ頭を振り向けてしゃがむ、横向きで走る途中" width="800">
<p><sub>元の絵、そのレイヤーとボーン、そして元の絵にないポーズを取る Unity のリグ。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](../plugins/unity-dev/skills/unity-2d-animation/SKILL.md) →
[`unity-2d-rendering`](../plugins/unity-dev/skills/unity-2d-rendering/SKILL.md)

絵は自分の ComfyUI で動く部位ごとに一枚のレイヤーに切り分けられ、腕や髪に隠れた部分は Qwen-Image-Edit が描き足し、Unity が PSB にボーン、メッシュ、ウェイトを書き込むので Skinning Editor の作業はいらず、通りは Qwen-Image-Layered が奥行きで分けて（どちらも Apache-2.0）視差スクロールにし、小物が自分のコピーと並ぶことはありません。同じレイヤーは Live2D Cubism にそのまま読み込める PSD としても出力され、Live2D のライセンスのもとで人が Cubism Editor でリグを組みます。顔は Cubism と同じ範囲のパラメータ（頭の角度、目の開き、視線、口の開き）で動き、まばたき、視線追従、リップシンクを備え、首振りは Marigold v2（Apache-2.0）の深度でずらします。上まぶたはメッシュで下り、その先で描かれた閉じ目に替わります。描かれたポーズのままの絵は、呼吸し、まばたきし、話す立ち絵になり、手に持った小物は切り出されて単独で揺れます。

### パラメータで動く顔と、そのままのポーズで待機する立ち絵

<div align="center">
<img src="media/face2d.gif" alt="Unity に並んだ四人のキャラクター。三人は正面向きで腕を広げ、レイヤーに切り分けられています。パーカーの配達ランナー、サンバイザーのテニス選手、ツインの巻き髪にフリルのドレスの少女で、それぞれ呼吸し、まばたきし、視線を動かし、少し首を振り、話します。四人目は描かれたポーズのままのテニス選手の立ち絵で、片手をバイザーに添え、もう片方でラケットを持っています。呼吸し、まばたきし、話し、ラケットとポニーテールがそれぞれ揺れます" width="774">
<p><sub>レイヤー分けした三人と立ち絵一枚。どれも一枚の絵から作り、Unity で同じ顔パラメータが動かします。</sub></p>
</div>

<div align="center">
<img src="media/face2d.jpg" alt="上段：一つの顔が目を閉じていく五コマのアップ。最初の四コマは同じ開いた目を上まぶたとまつ毛が少しずつ覆い、五コマ目は描かれた閉じ目です。下段：立ち絵のラケットを独立したレイヤーにしたもの（ガットの間は透明）、ラケットを消して肩を描き足した体、そして二つを重ね直したもの" width="800">
<p><sub>上：`eyeOpen` を 1 から 0 へ。まぶたのメッシュが開いた目の上に下り、最後に描かれた閉じ目に替わります。下：切り出したラケット、その下を描き足した体、重ねた結果。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](../plugins/unity-dev/skills/unity-2d-animation/SKILL.md)

`FaceDriver2D` は Cubism と同じ範囲の頭の角度、目の開き、視線、口の開きを受け取り、まばたき、注視、待機モーション、リップシンクを重ねます。上まぶたは独立したレイヤーで、肌とまつ毛の帯をボーンが開いた目の上に引き下ろすので、まばたきは滑らかに閉じ、最後の一段だけが描かれた絵への差し替えです。まつ毛を切り出せないキャラクターは三状態の差し替えのままです。目と口のレイヤーは自分が描く部分だけを持ち、周りの肌の縁はありません。描かれたポーズのままの絵は立ち絵になります。呼吸して揺れる一枚のメッシュ、目と口のパッチ、その上に名前を付けたパーツです。手に持った小物は専用のボーンに載る独立レイヤーとして切り出し、その下は描き足します。腕やポニーテールは専用のボーンに寄りかかり、きれいに切り出せないパーツは絵の中で揺れます。切り分けにはすべて gate があり、重ね直したレイヤーは元の絵と一致し、揺れの端まで回したパーツが自分の跡を見せてはいけません。

### 2D リグに小物とスケートボード

<div align="center">
<img src="media/guard.gif" alt="Unity で横から見た 2D の街の警備員。前の手に長い棒、後ろの腕に丸い盾。呼吸し、棒を振って攻撃し、棒を立てて走る。盾は腕の後ろで欠けずに残っている" width="339"> <img src="media/skate.gif" alt="Unity で横から見た、帽子とパーカーの 2D 配達員がスケートボードに乗っている。後ろ足で地面を蹴ってボードに戻し、しゃがんでオーリーをすると、両足を乗せたままボードが浮き上がる" width="281">
<p><sub>左：棒と盾がそれぞれ独立したレイヤーとして手についていく警備員。右：ボードに専用のボーンがあり、脚の IK がプッシュとオーリーの間も両足をボードに乗せておく配達員。</sub></p>
</div>

[`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](../plugins/unity-dev/skills/unity-2d-animation/SKILL.md)

小物は絵を切り分けるときに名前を付けます。手に持つ小物はその手の独立したレイヤーになり、腕に隠れた部分は小物自身の形から補います（丸い盾ならフィットさせた楕円から）。両足の下のボードには専用のボーンが付き、2 ボーンの脚 IK が足をボードに乗せ続けます。切り分けはゲートで確認し（小物に欠けを残さない、ボードは両方の靴底の下）、Unity のポーズも同様です：足がボードを踏み外したり、地面に沈んだりしません。

## 仕組み

```mermaid
flowchart LR
    A["あなたの依頼"] --> B["SKILL.md<br/>症状の表"]
    B --> C["reference/<br/>必要な部分だけ"]
    C --> D["scripts/ · resources/ · templates/"]
    D --> E{"ゲート<br/>終了コードと証拠"}
    E -->|不合格| C
    E -->|合格| F["完了（証拠付き）"]
```

- **言葉から正しい手順にたどり着きます**。各 skill は平易な言葉で書いた症状の表から始まり、六つの「まずここから」の skill が、ゲームプレイ（Unity でも Godot でも）・Unreal・UI・キャラクター・バックエンドの依頼を振り分けます。
- **助言ではなく、コードを動かします**。200 を超える Python スクリプト、200 を超える C# ファイル、40 を超える GDScript ファイル、40 を超える C++ ファイル、130 を超えるテンプレートを、メモを打ち直す代わりにプロジェクトへコピーして使います。
- **証明します**。手順の最後には、読んで確かめられるチェックがあります：probe スナップショット、journey test、再インポートした FBX、端末のログ、エラー行で判定するヘッドレスの Godot 実行。
- **コンテキストが軽く、plugin ごとに自己完結しています**。`SKILL.md` は振り分けるだけで、詳しい内容は状況が必要とするときに読み込まれます。skill 同士は Scope の節を通じて互いに引き継ぎ、`game-assets` の各 skill は、エンジンに依存しないファイルを自分の `reference/engine-handoff.md`（何をどこへ渡すかの表一つ）を通じてエンジン plugin に渡します。どの plugin もほかの plugin を必要とせず、コードが plugin をまたぐこともありません。ゲートがそれを禁じています。リグとモーションの一部のスクリプトは同じ plugin の隣の skill のスクリプトを呼び出します。一覧は [`tools/cross-skill-deps.txt`](../tools/cross-skill-deps.txt) にあり、その plugin は丸ごとインストールしてください。

## Skill 一覧

> [!TIP]
> どこから始めればよいか迷ったら、Unity のゲームプレイの依頼には `unity-gameplay`、Godot なら `godot-gameplay`、Unreal の依頼には `unreal-project`、Unity の UI の依頼には `unity-game-ui`、画像からリグ付きキャラクターを作るなら `game-character-pipeline`、バックエンド・オンライン・収益化の依頼には `unity-live-services` を使ってください。

### game-assets

エンジンに依存しません。これらの skill が書き出すファイル（FBX、`frames.json`、リグとモーションのデータ）は、エンジン plugin に渡します。

<details>
<summary><b>量産 —— AI アセット生成</b>：キャラクターの工程順、2D アート、オーディオ・動画・3D、リグとモーション、アセット台帳</summary>

| Skill | 使うとき |
|---|---|
| [`game-character-pipeline`](../plugins/game-assets/skills/game-character-pipeline/SKILL.md) | 画像からリグ付きキャラクターを作るなら**まずここから**。S0–S13 の各工程に、それぞれゲート |
| [`codex-visual`](../plugins/game-assets/skills/codex-visual/SKILL.md) | `codex` の画像モデルで作る 2D アート。一冊のアートバイブルでスタイルを保つ。フレーム列のキャラクターの一貫性と動きを測り、人が見る前にレビューシートを事前チェックする |
| [`comfyui-asset-generation`](../plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) | 自前の ComfyUI で作る音楽、効果音、動画、3D モデル、レイヤー分けした 2D アート。それぞれ一つのジョブで |
| [`mesh-texture-paint`](../plugins/game-assets/skills/mesh-texture-paint/SKILL.md) | 生成した 3D モデルのくすんだテクスチャを、コンセプトアートから一視点ずつ塗り直す。メッシュと UV はそのまま。メッシュがコンセプト画にどれだけ近いかも測る |
| [`sprite-from-video`](../plugins/game-assets/skills/sprite-from-video/SKILL.md) | キャラクターの静止画一枚を、生成した動画を通して透過スプライトのループにする |
| [`blender-character-rig`](../plugins/game-assets/skills/blender-character-rig/SKILL.md) | `character-autorig` が合わないときに Blender で手作りするリグ。FBX は再インポートで証明。生成メッシュの見えない内側シェルを切り取り、ショーケースから焼き直したローポリのゲームメッシュをゲート付きで作る |
| [`blender-retarget`](../plugins/game-assets/skills/blender-retarget/SKILL.md) | 既製のクリップを自分の Blender のリグへ。足滑り、ジッター、ポップでゲート |
| [`character-autorig`](../plugins/game-assets/skills/character-autorig/SKILL.md) | 自分の Auto-Rig Pro で、人型をローカルでリグ付け（ロングコートやちびキャラも）。コマンド一つで。繰り返し実行してリグの安定度を確かめられます（オプションの AI 検出は Blender のウィンドウを開きます） |
| [`humanoid-motion`](../plugins/game-assets/skills/humanoid-motion/SKILL.md) | 動きを一本のクリップに。二台カメラの動画から、骨格へ直接推定する |
| [`art-asset-registry`](../plugins/game-assets/skills/art-asset-registry/SKILL.md) | 生成したアセットがどこから来て、どれが古くなったか。追記専用の台帳一つで追う |

</details>

### unity-dev

Unity 6 の開発。最初のブリーフから、実機で動くビルドまで。

<details>
<summary><b>全ステージ共通 —— ターミナルと検索</b>：Unity CLI と、プロジェクト内で何でも探すこと</summary>

| Skill | 使うとき |
|---|---|
| [`unity-cli`](../plugins/unity-dev/skills/unity-cli/SKILL.md) | ターミナルから Unity を動かす。リトライしてよいかを終了コードが示す |
| [`unity-search`](../plugins/unity-dev/skills/unity-search/SKILL.md) | 「どこにある？何が参照している？」に、一本の Unity Search クエリで答える |

</details>

<details>
<summary><b>コンセプト</b>：ブリーフ、初日のプロジェクト設定、ゲームプレイの振り分け</summary>

| Skill | 使うとき |
|---|---|
| [`unity-game-brief`](../plugins/unity-dev/skills/unity-game-brief/SKILL.md) | アイデアを、ブリーフ、固定した見た目、ゲームプレイのプレビュー、遊べる一つのインタラクションにする |
| [`unity-new-project`](../plugins/unity-dev/skills/unity-new-project/SKILL.md) | 後から直すと高くつく初日の決定と、Editor なしで走るテスト |
| [`unity-gameplay`](../plugins/unity-dev/skills/unity-gameplay/SKILL.md) | ゲームプレイの依頼は**まずここから**。プロジェクトのフィンガープリントを取り、作業を振り分ける |

</details>

<details>
<summary><b>3C プロトタイプ</b>：入力、カメラ、2D と 3D のコントローラー、アニメーション、物理、プレイハーネス</summary>

| Skill | 使うとき |
|---|---|
| [`unity-input`](../plugins/unity-dev/skills/unity-input/SKILL.md) | 出なかったり二度出たりするジャンプ。ゲームプレイは一つの入力 struct だけを読む |
| [`unity-camera`](../plugins/unity-dev/skills/unity-camera/SKILL.md) | ガタつく、レベルの外を映す、壁を突き抜けるカメラ |
| [`unity-2d-controller`](../plugins/unity-dev/skills/unity-2d-controller/SKILL.md) | 坂を滑り落ちる、壁に張り付く 2D キャラクター。キネマティックなモーターを一つに |
| [`unity-3d-controller`](../plugins/unity-dev/skills/unity-3d-controller/SKILL.md) | `isGrounded` がちらつく、フレームレートでジャンプの高さが変わる。3D のモーターを一つに |
| [`unity-animation`](../plugins/unity-dev/skills/unity-animation/SKILL.md) | ステートから抜けない Animator、勝手に再生される攻撃 |
| [`unity-physics-2d`](../plugins/unity-dev/skills/unity-physics-2d/SKILL.md) | 発火しない 2D の衝突やトリガーを、Box2D 自身の語彙でトリアージ |
| [`unity-physics-3d`](../plugins/unity-dev/skills/unity-physics-3d/SKILL.md) | 発火しない衝突やトリガー、またはゲーム自身が積分するボール |
| [`unity-play-harness`](../plugins/unity-dev/skills/unity-play-harness/SKILL.md) | ゲームを操作できるようにする：一行の probe スナップショットと、不変条件をアサートする journey test |

</details>

<details>
<summary><b>バーティカルスライス —— 2D ワールド</b>：データとしてのレベル、グリッド盤面、タイルパレット、描画順と 2D ライト</summary>

| Skill | 使うとき |
|---|---|
| [`unity-2d-level`](../plugins/unity-dev/skills/unity-2d-level/SKILL.md) | データとしての 2D レベル。シード生成で、すべてのピックアップに到達できるか確かめる |
| [`unity-2d-grid`](../plugins/unity-dev/skills/unity-2d-grid/SKILL.md) | 正方形・アイソメトリック・ヘックスのグリッドで動く、タクティクスやタイルパズルの盤面ロジック |
| [`unity-tilemap`](../plugins/unity-dev/skills/unity-tilemap/SKILL.md) | 描いてもつながらないタイル。手持ちのシートから RuleTile を作り、グリッドごとにパレットを用意 |
| [`unity-2d-rendering`](../plugins/unity-dev/skills/unity-2d-rendering/SKILL.md) | 前後が逆に描かれるスプライト、すべてを黒くしてしまう `Light2D`、視差背景 |

</details>

<details>
<summary><b>バーティカルスライス —— 3D ワールド</b>：メトリクスどおりのグレーボックス、URP のライティング、NavMesh のエージェント</summary>

| Skill | 使うとき |
|---|---|
| [`unity-3d-level`](../plugins/unity-dev/skills/unity-3d-level/SKILL.md) | メトリクス表から組み、歩行 journey で証明する 3D のグレーボックス |
| [`unity-lighting`](../plugins/unity-dev/skills/unity-lighting/SKILL.md) | URP で、何も変わらないベイクや、ベイクした壁の横で真っ黒になるキャラクター |
| [`unity-navigation`](../plugins/unity-dev/skills/unity-navigation/SKILL.md) | 動かない、壁を抜けて歩くエージェント：NavMesh、リンク、Transform の所有権 |

</details>

<details>
<summary><b>バーティカルスライス —— システム</b>：ドアとピックアップ、ダメージ、敵 AI、シーンとセーブ</summary>

| Skill | 使うとき |
|---|---|
| [`unity-interaction`](../plugins/unity-dev/skills/unity-interaction/SKILL.md) | ちらつく、二度開く「E で開ける」。対象は一つ、プロンプトも一つ |
| [`unity-combat`](../plugins/unity-dev/skills/unity-combat/SKILL.md) | 二回当たる一振り、見張りをすり抜ける弾。ヒットは一回ずつ |
| [`unity-game-ai`](../plugins/unity-dev/skills/unity-game-ai/SKILL.md) | 壁越しに見つけてくる、決して諦めない敵。予算内に収める知覚 |
| [`unity-scene-flow`](../plugins/unity-dev/skills/unity-scene-flow/SKILL.md) | 二重になったマネージャー、壊れたセーブ。Boot シーンと、バージョン付きのアトミックなセーブ |

</details>

<details>
<summary><b>バーティカルスライス —— UI</b>：UI の振り分けと HUD、uGUI、UI Toolkit</summary>

| Skill | 使うとき |
|---|---|
| [`unity-game-ui`](../plugins/unity-dev/skills/unity-game-ui/SKILL.md) | UI の依頼は**まずここから**。UI システムを判定して振り分ける |
| [`unity-ui-ugui`](../plugins/unity-dev/skills/unity-ui-ugui/SKILL.md) | 何も描かない Canvas UI。六つのチェックのあと、アンカーと Layout Group |
| [`unity-ui-toolkit`](../plugins/unity-dev/skills/unity-ui-toolkit/SKILL.md) | 黙って何もしない USS プロパティ。UXML、flex レイアウト、バインディングも |

</details>

<details>
<summary><b>量産 —— アセット</b>：3D モデル、リグ付きキャラクター、スプライト、オーディオ、多言語</summary>

| Skill | 使うとき |
|---|---|
| [`unity-3d-models`](../plugins/unity-dev/skills/unity-3d-models/SKILL.md) | 3D モデルをゲームへ。予算はゲームカメラで見て選ぶ |
| [`unity-rigged-character`](../plugins/unity-dev/skills/unity-rigged-character/SKILL.md) | Unity で T ポーズになるリグ付き FBX：インポート、Avatar、Animator、ゲームプレイ用リグ |
| [`unity-2d-sprites`](../plugins/unity-dev/skills/unity-2d-sprites/SKILL.md) | スクリプトでスライスするスプライトシートと、再生できるクリップにするコマ |
| [`unity-2d-animation`](../plugins/unity-dev/skills/unity-2d-animation/SKILL.md) | PSB から作るスケルタル 2D キャラクター。小物と脚 IK も含めスクリプトでリグ付け、スキンと装備はランタイムで切り替え |
| [`unity-2d-pixel-perfect`](../plugins/unity-dev/skills/unity-2d-pixel-perfect/SKILL.md) | ぼける、カメラが動くとちらつく、継ぎ目が出るドット絵 |
| [`unity-sprite-atlas`](../plugins/unity-dev/skills/unity-sprite-atlas/SKILL.md) | 同じドローコールに載せたいスプライトを、スクリプトから V2 アトラスにパック |
| [`unity-audio`](../plugins/unity-dev/skills/unity-audio/SKILL.md) | ゲームの音を悪くせずに、オーディオのメモリと CPU を削る。再インポートの前に報告する |
| [`unity-localization`](../plugins/unity-dev/skills/unity-localization/SKILL.md) | 複数言語での出荷。破綻しやすい箇所である CJK フォントのパイプラインも含めて |

</details>

<details>
<summary><b>仕上げと最適化</b>：ゲームフィール、URP、移行、プロファイリング、シーンのコスト、検証</summary>

| Skill | 使うとき |
|---|---|
| [`unity-game-feel`](../plugins/unity-dev/skills/unity-game-feel/SKILL.md) | 手応えのないヒット。ゲームプレイのイベントごとに、予算付きのフィードバック行を一つ |
| [`unity-render-urp`](../plugins/unity-dev/skills/unity-render-urp/SKILL.md) | 出てこないポストプロセスと、出荷前にレビューする Render Graph の機能 |
| [`unity-urp-migration`](../plugins/unity-dev/skills/unity-urp-migration/SKILL.md) | Built-in から URP へ、ゲート付きの五つのフェーズで。途中まで移行したプロジェクトの診断も |
| [`unity-profiling`](../plugins/unity-dev/skills/unity-profiling/SKILL.md) | 遅いフレーム、ばらつくフレームが何をしているか。比べられる 90 フレームの窓で |
| [`unity-scene-optimisation`](../plugins/unity-dev/skills/unity-scene-optimisation/SKILL.md) | カウンターがコストを特定したあとの修正。同じカウンターで読み戻す |
| [`unity-debug`](../plugins/unity-dev/skills/unity-debug/SKILL.md) | 目に見えない変更の検証。まずハーネスが本当のことを言っていると証明してから |

</details>

<details>
<summary><b>出荷</b>：実機テスト、Android、iOS、Web</summary>

| Skill | 使うとき |
|---|---|
| [`unity-device-testing`](../plugins/unity-dev/skills/unity-device-testing/SKILL.md) | 実機のスマートフォンでの受け入れ。エージェントが操作し、物理的な手順は人が行う |
| [`unity-android-release`](../plugins/unity-dev/skills/unity-android-release/SKILL.md) | 署名済みの APK または AAB。成果物を読み返して証明する |
| [`unity-ios-build`](../plugins/unity-dev/skills/unity-ios-build/SKILL.md) | Xcode を開かずに、Unity プロジェクトを iPhone で動くアプリにする |
| [`unity-web-release`](../plugins/unity-dev/skills/unity-web-release/SKILL.md) | 待ってもらえるほど小さく速い WebGL／WebGPU ビルド |

</details>

<details>
<summary><b>バックエンドと収益化</b>：バックエンドの規律、Gaming Services、課金、広告、マルチプレイヤー、ボイス</summary>

| Skill | 使うとき |
|---|---|
| [`unity-live-services`](../plugins/unity-dev/skills/unity-live-services/SKILL.md) | バックエンド・オンライン・収益化の入口。オフライン経路、マルチプレイヤーのトポロジー、SDK とストア申告の境目 |
| [`unity-ugs`](../plugins/unity-dev/skills/unity-ugs/SKILL.md) | 何も初期化されておらず例外を投げるサービス。Gaming Services を正しい順で |
| [`unity-iap`](../plugins/unity-dev/skills/unity-iap/SKILL.md) | 二重に、あるいはまったく付与されないコンテンツ。In-App Purchasing v5 を呼び出し単位で |
| [`unity-ads-levelplay`](../plugins/unity-dev/skills/unity-ads-levelplay/SKILL.md) | 広告が出ない、広告の依存でビルドが壊れる。LevelPlay で、初期化より前に同意を取る |
| [`unity-multiplayer-services`](../plugins/unity-dev/skills/unity-multiplayer-services/SKILL.md) | プレイヤーが同じゲームに入るまで。参加コードからホスト移行まで |
| [`unity-vivox`](../plugins/unity-dev/skills/unity-vivox/SKILL.md) | 参加は成功したのに誰にも聞こえないボイス。Vivox のチャットを、サインインからプッシュトゥトークまで |

</details>

### godot-dev

Godot 4 の開発。空のプロジェクトからエクスポートしたビルドまで、Godot が許す範囲で一歩ずつヘッドレスに確かめます。

<details>
<summary><b>全ステージ共通 —— ターミナル、検証、バージョン</b>：ターミナルからの Godot、ヘッドレスのゲート、新しいエンジンに残る古いコード</summary>

| Skill | 使うとき |
|---|---|
| [`godot-cli`](../plugins/godot-dev/skills/godot-cli/SKILL.md) | ターミナルから Godot を動かす。ヘッドレス実行、`-s` スクリプト、終了コードを信用しない判定 |
| [`godot-verify`](../plugins/godot-dev/skills/godot-verify/SKILL.md) | 変更が動くことをヘッドレスで証明する。スクリプト・シーン・シェーダーをすべて読み込み、シーンを N フレーム動かし、出力から PASS か FAIL を読む |
| [`godot-version-guard`](../plugins/godot-dev/skills/godot-version-guard/SKILL.md) | Godot 4 のプロジェクトに残る Godot 3 のコード。`yield`、`onready`、`KinematicBody2D` を見つけ、変換し、API と照合する |

</details>

<details>
<summary><b>コンセプト</b>：初日のプロジェクト設定、言語、シーンファイル、ゲームプレイの振り分け</summary>

| Skill | 使うとき |
|---|---|
| [`godot-new-project`](../plugins/godot-dev/skills/godot-new-project/SKILL.md) | 初日の設定、入力マップ、コミットすべき `.uid` と `.import` ファイル。ヘッドレスのインポートで確かめる |
| [`godot-gdscript`](../plugins/godot-dev/skills/godot-gdscript/SKILL.md) | 失敗をはっきり示す GDScript。静的型、警告をエラーに、ハングしない signal と `await` |
| [`godot-csharp`](../plugins/godot-dev/skills/godot-csharp/SKILL.md) | Godot の .NET ビルドでの C#。ソリューション構成、signal、エクスポートするプロパティ、GDScript との相互呼び出し。ガイダンスとして書いています（チェックは標準ビルドで実行） |
| [`godot-scene-files`](../plugins/godot-dev/skills/godot-scene-files/SKILL.md) | `.tscn` と `.tres` を、ID、uid、インスタンス化したシーンを壊さずにテキストとして編集する。スクリプトからシーンを組み立てる |
| [`godot-gameplay`](../plugins/godot-dev/skills/godot-gameplay/SKILL.md) | Godot のゲームプレイの依頼は**まずここから**。プロジェクトのフィンガープリントを取り、作業を振り分ける |

</details>

<details>
<summary><b>3C プロトタイプ</b>：入力、カメラ、2D と 3D のコントローラー、アニメーション、物理、プレイハーネス</summary>

| Skill | 使うとき |
|---|---|
| [`godot-input`](../plugins/godot-dev/skills/godot-input/SKILL.md) | 出なかったり二度出たりするジャンプ。アクションは物理ティックごとに一度だけ読み、キー割り当ての変更は保存する |
| [`godot-camera`](../plugins/godot-dev/skills/godot-camera/SKILL.md) | ガタつく、レベルの外を映す、壁を突き抜ける Camera2D や Camera3D |
| [`godot-2d-controller`](../plugins/godot-dev/skills/godot-2d-controller/SKILL.md) | CharacterBody2D のプラットフォーマーやトップダウンのモーター。コヨーテタイム、ジャンプバッファ、坂、一方通行の足場 |
| [`godot-3d-controller`](../plugins/godot-dev/skills/godot-3d-controller/SKILL.md) | 坂や段差の上の CharacterBody3D。三人称、一人称、レーンランナー、クリック移動 |
| [`godot-animation`](../plugins/godot-dev/skills/godot-animation/SKILL.md) | ステートから抜けない AnimationTree や、滑る足。ステートマシン、ブレンドスペース、ルートモーション |
| [`godot-physics`](../plugins/godot-dev/skills/godot-physics/SKILL.md) | 発火しない `body_entered`、すり抜ける高速な物体、外れるレイキャスト。2D でも 3D でも |
| [`godot-play-harness`](../plugins/godot-dev/skills/godot-play-harness/SKILL.md) | ゲームを操作できるようにする。シチュエーションから起動し、スクリプトから入力し、実行ごとに一本のタイムライン |

</details>

<details>
<summary><b>バーティカルスライス —— ワールドと流れ</b>：タイルのレベル、2D と 3D の見た目、シーンとセーブ</summary>

| Skill | 使うとき |
|---|---|
| [`godot-tilemap`](../plugins/godot-dev/skills/godot-tilemap/SKILL.md) | タイルシートやデータから作る TileMapLayer のレベル。アトラス、テレイン、物理とナビゲーションのレイヤー |
| [`godot-2d-rendering`](../plugins/godot-dev/skills/godot-2d-rendering/SKILL.md) | 後ろに描かれてしまうスプライト、2D ライトやキャンバスシェーダー、くっきり保ちたいピクセルアート |
| [`godot-rendering-3d`](../plugins/godot-dev/skills/godot-rendering-3d/SKILL.md) | 暗い、または平板な 3D シーン。レンダラー、Environment、ライト、影、GI、マテリアル |
| [`godot-scene-flow`](../plugins/godot-dev/skills/godot-scene-flow/SKILL.md) | シーン切り替え、ロード画面、ポーズ、`user://` へのバージョン付きセーブを、一つの autoload の裏で |

</details>

<details>
<summary><b>バーティカルスライス —— UI</b>：レイアウト、テーマ、フォーカス、言語</summary>

| Skill | 使うとき |
|---|---|
| [`godot-ui`](../plugins/godot-dev/skills/godot-ui/SKILL.md) | ウィンドウサイズや言語を変えたり、ゲームパッドで操作したりすると崩れる HUD やメニュー |

</details>

<details>
<summary><b>量産 —— アセット</b>：3D モデル、リグ付きキャラクター、スプライト、2D リグ、オーディオ</summary>

| Skill | 使うとき |
|---|---|
| [`godot-3d-models`](../plugins/godot-dev/skills/godot-3d-models/SKILL.md) | glTF をゲームへ。インポート設定、コリジョンと LOD、予算の行に照らした監査 |
| [`godot-rigged-character`](../plugins/godot-dev/skills/godot-rigged-character/SKILL.md) | `game-assets` のリグ付き GLB を、インポート時に Godot のヒューマノイドプロファイルへリターゲット。クリップ、小物、スプリングボーンも |
| [`godot-2d-sprites`](../plugins/godot-dev/skills/godot-2d-sprites/SKILL.md) | `frames.json` やシートから SpriteFrames と AnimatedSprite2D を作る。ピクセルアートはくっきりと |
| [`godot-2d-rig`](../plugins/godot-dev/skills/godot-2d-rig/SKILL.md) | レイヤー分けした `rig2d.json` のキャラクターを、ウェイト付きパーツと 2D IK を持つ Skeleton2D のシーンに |
| [`godot-audio`](../plugins/godot-dev/skills/godot-audio/SKILL.md) | 鳴らない、遅れる、割れる音。バス、2D と 3D のプレイヤー、音楽のループ、インポート設定 |

</details>

<details>
<summary><b>仕上げと出荷</b>：テスト、プロファイリング、エクスポート</summary>

| Skill | 使うとき |
|---|---|
| [`godot-testing`](../plugins/godot-dev/skills/godot-testing/SKILL.md) | アドオンなしでヘッドレスに走る GDScript の単体テスト。エラーはそれぞれのテストに紐づけ、CI 向けの終了コードを返す |
| [`godot-profiling`](../plugins/godot-dev/skills/godot-profiling/SKILL.md) | 遅いフレームが何をしているかを、変更の前後で比べるモニターの窓で |
| [`godot-export`](../plugins/godot-dev/skills/godot-export/SKILL.md) | エクスポートプリセットを確かめ、`.pck` をヘッドレスで作って実行する。デスクトップ、Web、モバイルのビルドはテンプレートで |

</details>

### unreal-dev

Unreal Engine 5 の開発をコマンドラインから：C++、モジュールとビルド、ヘッドレスのエディタ実行、テスト、パッケージング、アセットのインポート、ゲームプレイのシステム。

<details>
<summary><b>全ステージ共通 —— プロジェクト、ビルド、ログ</b>：まずプロジェクトを読み、ターミナルからコンパイルし、エディタをヘッドレスで動かし、書き出したものを読む</summary>

| Skill | 使うとき |
|---|---|
| [`unreal-project`](../plugins/unreal-dev/skills/unreal-project/SKILL.md) | Unreal の依頼は**まずここから**。`.uproject`、エンジン、モジュール、プラグイン、ターゲットを読み、エディタの MCP をファイルから見つけて、作業を振り分ける |
| [`unreal-mcp`](../plugins/unreal-dev/skills/unreal-mcp/SKILL.md) | プロジェクトの横にエディタの MCP が設定されているとき。MCP かコマンドラインかを選び、最初の呼び出しは読み取りだけにし、MCP での編集はどれもビルド、テスト、ログで確かめる |
| [`unreal-compile-loop`](../plugins/unreal-dev/skills/unreal-compile-loop/SKILL.md) | ターミナルからタイムアウト付きで C++ をビルドし、ビルドツールの出力から最初の本当のエラーを読む。Live Coding か、エディタを閉じての再ビルド |
| [`unreal-editor-python`](../plugins/unreal-dev/skills/unreal-editor-python/SKILL.md) | エディタをコマンドラインのツールとして。Python スクリプトとコマンドレットをタイムアウト付きでヘッドレスに動かし、sentinel 行とログで判定する |
| [`unreal-config-logs`](../plugins/unreal-dev/skills/unreal-config-logs/SKILL.md) | 実行の前に ini の重なりとコンソール変数を lint して追い、実行の後にログとクラッシュのフォルダーを走査する |

</details>

<details>
<summary><b>コンセプト —— C++ とコードのモデル</b>：リフレクション、モジュールとターゲット、C++ と Blueprint の境目</summary>

| Skill | 使うとき |
|---|---|
| [`unreal-cpp-reflection`](../plugins/unreal-dev/skills/unreal-cpp-reflection/SKILL.md) | `UCLASS`、`UPROPERTY`、`UFUNCTION` とその指定子、オブジェクトの生成とガベージコレクション。ヘッダーの lint 付き |
| [`unreal-modules-build`](../plugins/unreal-dev/skills/unreal-modules-build/SKILL.md) | Build.cs、Target.cs、`.uplugin` をビルドの前にテキストとして確かめる。未解決の外部シンボルを、足りないモジュールまでたどる |
| [`unreal-blueprint-boundary`](../plugins/unreal-dev/skills/unreal-blueprint-boundary/SKILL.md) | C++ が持つものと、Blueprint の子クラスが調整するもの。ネイティブイベントと実装可能イベント、データアセット、ソフト参照 |

</details>

<details>
<summary><b>ゲームプレイ</b>：フレームワークのクラス、入力、アビリティ、レプリケーション</summary>

| Skill | 使うとき |
|---|---|
| [`unreal-gameplay-framework`](../plugins/unreal-dev/skills/unreal-gameplay-framework/SKILL.md) | GameMode、GameState、PlayerController、PlayerState、Character とサブシステム。どの状態がどこに住むか、スポーンの流れ |
| [`unreal-enhanced-input`](../plugins/unreal-dev/skills/unreal-enhanced-input/SKILL.md) | Input Action、Mapping Context、C++ でのバインド。押しても何も起きないキー |
| [`unreal-gas`](../plugins/unreal-dev/skills/unreal-gas/SKILL.md) | Gameplay Ability System。コンポーネントのオーナーとアバター、アトリビュートセット、アビリティ、エフェクト、タグ |
| [`unreal-replication`](../plugins/unreal-dev/skills/unreal-replication/SKILL.md) | レプリケートするプロパティ、RPC と所有、関連性と Iris。黙って失敗するものを見つける lint 付き |

</details>

<details>
<summary><b>量産 —— アセットとアニメーション</b>：スクリプトでのインポート、リグ付きキャラクター、アニメーションインスタンス</summary>

| Skill | 使うとき |
|---|---|
| [`unreal-asset-import`](../plugins/unreal-dev/skills/unreal-asset-import/SKILL.md) | メッシュ、テクスチャ、アニメーションをエディタのスクリプトでインポートする。先に予算の行と照らしたプランから |
| [`unreal-rigged-character`](../plugins/unreal-dev/skills/unreal-rigged-character/SKILL.md) | `game-assets` のリグ付き人型を一つの骨格に。ロールマップからの IK Rig のチェーン、IK Retargeter、一括リターゲット、小道具のソケット |
| [`unreal-animation`](../plugins/unreal-dev/skills/unreal-animation/SKILL.md) | Animation Blueprint の下で動く C++ のアニメーションインスタンス。モンタージュ、通知と通知ステート、ルートモーション |

</details>

<details>
<summary><b>仕上げと出荷</b>：オートメーションテスト、パッケージング</summary>

| Skill | 使うとき |
|---|---|
| [`unreal-automation-tests`](../plugins/unreal-dev/skills/unreal-automation-tests/SKILL.md) | オートメーションテストとスペックをコマンドラインから動かし、JSON レポートを判定として読む |
| [`unreal-packaging`](../plugins/unreal-dev/skills/unreal-packaging/SKILL.md) | タイムアウト付きの `RunUAT BuildCookRun`。ビルド、クック、ステージ、パッケージを、そのログと書き出したもので判定する |

</details>

## コントリビュート

ツール、チェック、リポジトリのルール：[CONTRIBUTING.md](CONTRIBUTING.md)。各リリースの内容：[CHANGELOG.md](../CHANGELOG.md)。

## ライセンス

ライセンスは MIT です。詳しくは [LICENSE](../LICENSE) を参照してください。他のプロジェクトから移植したコードは、それぞれ元のライセンスのままです：[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)。
