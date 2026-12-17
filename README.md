# AI Gate Switcher

A QGIS plugin that lets you choose which layers and layouts an AI assistant connected through an MCP plugin can see, and switch between that restricted project and your full one.

![QGIS](https://img.shields.io/badge/QGIS-3.44%2B-green)
![Version](https://img.shields.io/badge/version-0.1.0-blue)
![Status](https://img.shields.io/badge/status-experimental-orange)

[日本語はこちら](#日本語)

---

## English

**Limit what the AI sees, not what it can do.** The plugin does not restrict any MCP command: within what you let through, your MCP plugin works as usual.

**This plugin prevents mistakes. It is not a security sandbox.** Read [Limits](#limits) before using it with personal data.

The interface is in English, and in Japanese when QGIS is set to Japanese.

### Two modes

| Mode | What is in the project | Registered MCP plugins |
|---|---|---|
| Normal mode | Every layer and layout | Disabled |
| AI mode | Only what you checked, in a working copy | Enabled |

The original project file keeps everything. AI mode works on a copy named `<project>_ai.qgz` next to it.

### Getting started

1. Save your project as a `.qgz` or `.qgs` file.
2. Open the panel with the yin-yang toolbar icon.
3. On the **MCP** tab, check the MCP plugin you use. AI mode cannot be turned on until one is registered.
4. On the **Layers** tab, check the layers the AI may see. Checking a group checks every layer in it now; layers added to the group later are not checked.
5. On the **Layouts** tab, check the print layouts the AI may see.
6. Press **Switch to AI mode**, or use the arrow next to the toolbar icon.
7. Start the MCP server. It starts by itself only if the MCP plugin is set to auto-start.

Nothing is checked at first, so nothing passes until you say so.

### Going back to normal mode

Press **Switch to normal mode**. The plugin then:

1. Stops and disables the registered MCP plugins. If one cannot be stopped, nothing is switched.
2. Asks which layouts made in AI mode to bring into the original project. Existing layouts are never overwritten; a layout with the same name is added as `name (AI)`.
3. Saves the copy, opens the original and adds the chosen layouts.

In a project that has been switched at least once, an MCP plugin enabled by hand in normal mode is disabled again within about a second.

A disabled plugin stays disabled after restarting QGIS. To use it with another project, enable it in the Plugin Manager.

### What AI mode removes

- Layers that are not checked
- Virtual layers, because their definition contains the location of other data
- Layers joined to a removed layer
- Groups left without layers
- Layouts that are not checked, and reports

### What you should know about the copy

- **Data is shared, not copied.** The copy points to the same files and databases. Editing features in AI mode changes your real data.
- **The filter works on whole layers, not columns.** Every attribute of a checked layer is visible.
- **Text and pictures inside checked layouts stay as they are.**
- Project variables, map themes, bookmarks and project metadata stay. The confirmation dialog lists most of them.
- Layers, styles and project settings changed in AI mode stay in the copy. Only layouts can be brought back. The copy is rebuilt at the next switch.
- AI mode cannot be turned on while there are memory (scratch) layers or unsaved edits.

### Limits

- Code running inside QGIS, or an AI assistant with access to your disk, can still read files. Removing a layer from the project does not protect the file behind it.
- Only MCP plugins you register, plus QGIS MCP when it is running, are watched. An unregistered MCP plugin is not noticed.
- An assistant that can run code in QGIS can also call this plugin.
- Stopping the server in normal mode is checked about once a second, so there is a short window after an MCP plugin is started by hand.

If personal data must never reach an AI service, do not connect one to the computer or the QGIS that holds it.

### Requirements and testing

- QGIS 3.44 to 4.x
- Tried with [QGIS MCP](https://github.com/nkarasiak/qgis-mcp) 0.16.1 on QGIS 4.2.2 (Linux, Flatpak). QGIS 3.44 was tested without a screen only. Windows and macOS have not been tested.

### License

GNU General Public License v2. See [LICENSE](LICENSE).

---

## 日本語

MCP プラグインで接続した AI に、どのレイヤーとレイアウトを見せるかを選び、絞り込んだプロジェクトと全体のプロジェクトを切り替える QGIS プラグインです。

**機能は絞らず、見せる範囲を絞る。** MCP の命令は制限しません。通した範囲の中では、お使いの MCP プラグインをそのまま使えます。

**操作ミスを防ぐための仕組みで、情報を守り切る仕組みではありません。** 個人情報を扱う前に、[限界](#限界)を読んでください。

### 2つのモード

| モード | プロジェクトの中身 | 登録した MCP プラグイン |
|---|---|---|
| 通常モード | すべてのレイヤーとレイアウト | 無効 |
| AIモード | チェックしたものだけ（作業用の写し） | 有効 |

元のプロジェクトファイルには、すべて残ります。AIモードでは、同じフォルダの `<プロジェクト名>_ai.qgz` という写しを使います。

### 使い方

1. プロジェクトを `.qgz` または `.qgs` で保存します。
2. ツールバーの陰陽のアイコンで画面を開きます。
3. **MCP** タブで、使っている MCP プラグインにチェックを付けます。登録するまで、AIモードには切り替えられません。
4. **レイヤー** タブで、AI に通すレイヤーにチェックを付けます。グループのチェックは、今入っているレイヤーが対象です。後から追加したレイヤーには付きません。
5. **レイアウト** タブで、AI に通すレイアウトにチェックを付けます。
6. **AIモードへ切り替える** を押します。アイコン横の▽からも切り替えられます。
7. MCP サーバーを起動します。MCP プラグインが自動起動の設定なら、操作は要りません。

最初はどれもチェックされていないので、指定するまで何も通りません。

### 通常モードへ戻る

**通常モードへ切り替える** を押すと、次の順に進みます。

1. 登録した MCP プラグインを停止して、無効にします。止まらない場合は、切り替えません。
2. AIモードで作ったレイアウトのうち、元へ取り込むものを選びます。上書きはしません。同じ名前のものは「名前 (AI)」として追加します。
3. 写しを保存し、元のプロジェクトを開いて、選んだレイアウトを加えます。

一度でも切り替えたプロジェクトでは、通常モードで MCP プラグインを手で有効にしても、約1秒で無効に戻ります。

無効にしたプラグインは、QGIS を再起動しても無効のままです。別のプロジェクトで使うときは、「プラグインの管理」で有効にしてください。

### AIモードで外れるもの

- チェックのないレイヤー
- 仮想レイヤー（定義に他のデータの場所が含まれるため）
- 外すレイヤーと結合しているレイヤー
- レイヤーがなくなったグループ
- チェックのないレイアウトと、レポート

### 写しについて知っておくこと

- **データは複製されません。** 写しは同じファイルやデータベースを参照します。AIモードで地物を編集すると、実際のデータが変わります。
- **絞れるのはレイヤー単位で、列単位ではありません。** チェックしたレイヤーの属性は、すべて見えます。
- **チェックしたレイアウトの中の文字と画像は、そのまま残ります。**
- プロジェクト変数、地図テーマ、ブックマーク、プロジェクトのメタデータは残ります。多くは切り替え前の確認画面に表示します。
- AIモードで変えたレイヤー、スタイル、設定は写しに残ります。元へ戻せるのはレイアウトだけです。写しは次の切り替えで作り直します。
- メモリレイヤー（一時レイヤー）や未保存の編集があると、AIモードに切り替えられません。

### 限界

- QGIS の中で動くコードや、ディスクを読める AI は、ファイルを読めます。レイヤーをプロジェクトから外しても、元のファイルは守られません。
- 見張るのは、登録した MCP プラグインと、起動中の QGIS MCP だけです。登録していない MCP プラグインには気づきません。
- QGIS 内でコードを実行できる AI は、このプラグインの処理も呼べます。
- 通常モードの見張りは約1秒ごとです。MCP プラグインを手で起動した直後には、短い隙間があります。

個人情報を AI のサービスに絶対に渡してはいけない場合は、そのデータがある PC や QGIS に AI を接続しないでください。

### 動作環境と確認の範囲

- QGIS 3.44 から 4.x
- [QGIS MCP](https://github.com/nkarasiak/qgis-mcp) 0.16.1 と QGIS 4.2.2（Linux、Flatpak）で試しています。QGIS 3.44 は画面なしのテストのみです。Windows と macOS は未確認です。
- 画面の表示は英語です。QGIS の言語が日本語のときは、日本語になります。

### ライセンス

GNU General Public License v2（[LICENSE](LICENSE)）
