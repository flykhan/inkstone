# Markdown 与数学公式手册

这份手册对应 `app/markdown_render.py`（Markdown）与 `app/markdown_math.py`（数学）两个模块。下面每条语法都在这台机器上用渲染器跑过，示例是渲染器实际接受的形式，输出 class 也是实际产出的。

读者对象是在后台写文章的人。查语法看第二节起的分组；想整段复制去写新文章，直接跳到文末的「完整示例文章」。

---

## 一、支持的语法范围

| 来源 | 扩展 | 提供什么 |
| :--- | :--- | :--- |
| 标准库 | `tables` | 管道表格，支持列对齐 |
| 标准库 | `sane_lists` | 列表前后空行规则、有序列表起始号 |
| 标准库 | `nl2br` | 单换行即换行 |
| 标准库 | `footnotes` | `[^1]` 脚注与文末注释区 |
| 标准库 | `def_list` | 术语 / 定义列表 |
| 标准库 | `abbr` | `*[HTML]: …` 缩写展开 |
| 标准库 | `attr_list` | `{: .class #id key="value"}` 附加属性 |
| 标准库 | `md_in_html` | `<div markdown="1">` 里继续解析 Markdown |
| 标准库 | `admonition` | `!!! note "标题"` 提示块 |
| 标准库 | `toc` | 标题自动 `id`、`[TOC]` 目录 |
| pymdownx | `superfences` | 围栏代码（含嵌套、缩进内嵌） |
| pymdownx | `highlight` | 服务端 Pygments 着色，语言类名 `language-<lang>` |
| pymdownx | `tasklist` | `- [ ]` / `- [x]` 任务列表 |
| pymdownx | `details` | `??? note "标题"` 折叠块 |
| pymdownx | `blocks.admonition` | `/// note \| 标题` 提示块的另一种写法 |
| pymdownx | `blocks.details` | `/// details \| 标题` 折叠块的另一种写法 |
| pymdownx | `tilde` | `~~删除~~`、`~下标~` |
| pymdownx | `caret` | `^上标^`、`^^下划线^^` |
| pymdownx | `mark` | `==高亮==` |
| pymdownx | `arithmatex` | 识别 `$…$`、`\(…\)`，交给数学模块 |

数学部分另有一层预处理：块级公式先抽成占位符，等 Markdown 解析完再换回 MathML，这样公式里的 `_ * \ &` 不会被当成 Markdown 语法。

---

## 二、基础语法

### 标题

````markdown
# 一级标题
## 二级标题
### 三级标题

另一种写法（下划线式）
---
````

`#` 到 `######` 六级都可用，`===` 与 `---` 的下划线式也会被识别。标题会生成 `id`，中文原样保留、空格转成 `-`（`## 关于 O(n^2) 的说明` → `id="关于-o-n-2-的说明"`），同名标题第二个开始加 `_1` 后缀。二级、三级标题末尾追加一个 `#` 锚点链接，一级和四级以下不加。

文章标题由后台单独填写，正文里的 `#` 会渲染成页面上的 h1，所以正文从 `##` 开始更整齐。

### 段落与换行

````markdown
第一行
第二行（单换行）

空一行开始新段落。
````

渲染器开了 `nl2br`，单换行直接输出 `<br>`，两段之间空一行才是新段落。标准 CommonMark 里单换行只是空格，这里按中文写作习惯改了。

### 强调与行内样式

````markdown
*斜体* 或 _斜体_
**加粗** 或 __加粗__
***粗斜***
~~删除线~~
==高亮==
^^下划线^^
H~2~O 下标
E=mc^2^ 上标
````

分别输出 `<em>`、`<strong>`、`<strong><em>`、`<del>`、`<mark>`、`<ins>`、`<sub>`、`<sup>`。上下标的内容里可以再带 `+`、`-` 之类的符号：`x^a+b^` → x<sup>a+b</sup>，需要多字符上下标时把整串写在一对符号里。

下划线 `^^…^^` 和链接不冲突，但 `^` 在数学公式里另有含义，混着写时注意成对。

### 链接与图片

````markdown
[站内链接](/about)
[外链](https://example.com "悬停标题")
<https://example.com>
![配图说明](/uploads/demo-cover-1.svg)

![带属性的图](/uploads/demo-cover-1.svg){: .wide width="320"}
````

链接输出 `<a href>`，尖括号写法自动补成链接。图片渲染成 `<img>`，并且渲染器会自动补 `loading="lazy"` 和 `decoding="async"`，不用手写。`{: .wide width="320"}` 是 `attr_list` 语法，属性会合进 `<img>` 标签。

站内图片（`src` 以 `/uploads/` 或 `/static/` 开头）还会被读出真实像素尺寸，自动补上 `width` / `height` 属性，让浏览器在图片下载完成前就留出位置，避免正文往下跳（CLS）。尺寸是从文件里读的（PNG 的 IHDR、JPEG 的 SOF、WebP 的 VP8/VP8L/VP8X、GIF 的逻辑屏幕描述符，SVG 取根标签的 `width`/`height` 或 `viewBox`），不依赖 Pillow。外链图片、`..` 之类越出站内目录的路径、以及读不到尺寸的文件都不加这两个属性，只在日志里记一条 warning；想要固定显示尺寸时仍可手写 `{: width="320"}`。

图片的方括号里写替代文字，正文首图会被拿去当分享图（Open Graph）和卡片封面。

### 分隔线

````markdown
---
````

输出 `<hr>`。三个以上的 `-`、`*`、`_` 独占一行都行，但 `---` 紧跟在一行文字下面时会被当成二级标题的下划线，前后留空行最稳。

### 引用块

````markdown
> 一行引用
> 同一段的第二行

> 第一段
>
> 第二段
````

输出 `<blockquote>`，空 `>` 行分段，`> >` 是嵌套引用。引用里的单换行同样变 `<br>`。

### 目录

````markdown
[TOC]
````

输出 `<div class="toc">`，列出全部二级、三级标题（`toc_depth` 是 2-3）。文章页右侧的目录栏是另一套，由模板生成，和这个 `[TOC]` 互不影响。

---

## 三、列表与任务

````markdown
- 无序项
- 第二项
    - 缩进两个或四个空格是下一层

1. 第一
2. 第二
3. 第三

3. 从 3 开始编号
4. 于是这是 4
````

无序列表输出 `<ul>`，有序列表 `<ol>`；嵌套靠缩进（两个或四个空格都行），`-`、`*`、`+` 三种符号可以混着写，会并进同一个 `<ul>`。有序列表用首个序号决定起始值，输出 `<ol start="3">`。

任务列表：

````markdown
- [ ] 还没做
- [x] 已经做完
````

输出 `<ul class="task-list">`，每项是 `<li class="task-list-item">`，里面一个带 `disabled` 的 `<input type="checkbox">`。方框在页面上不可点，只是状态展示。

列表项里放代码块、表格、公式都需要缩进到列表项内部：

````markdown
1. 第一步

    ```python
    print("缩进四个空格")
    ```

    公式也一样：

    $$a^2 + b^2 = c^2$$
````

---

## 四、表格

````markdown
| 左对齐 | 居中 | 右对齐 |
| :--- | :---: | ---: |
| 1 | 2 | 3 |
| 长内容 | `code` | ~~旧~~ / ==新== |
````

输出 `<table>`，对齐方式写在 `<th>`、`<td>` 的 `style="text-align: …"` 上（`:---` 左、`:---:` 中、`---:` 右），不需要额外的 class。单元格里可以放行内代码、删除线、高亮、行内公式。

单元格内的竖线要转义，否则会被当成分列符：

````markdown
| 表达式 | 说明 |
| :--- | :--- |
| `a \| b` | 竖线写在反引号里 |
````

表格首行是表头，第二行是分隔行。某行比表头多出的单元格会被丢弃，少的部分补空单元格。

渲染器会把每张表包进一个可聚焦的滚动容器 `<div class="table-scroll" role="region" tabindex="0" aria-label="表格 N">`，`N` 按页内出现顺序从 1 开始编号——一页里有好几张表时，屏幕阅读器的「区域」列表才不会出现一堆同名的「表格」。同时所有 `<th>` 都会补上 `scope`：表头行的单元格是 `scope="col"`；手写 HTML 表格里 `<tbody>` 行首的 `<th>` 视为行标题，用 `scope="row"`。已有 `scope` 的标签不会被覆盖，重复渲染也不会套第二层容器。

---

## 五、代码

行内代码用反引号，内容里有反引号时外面加一层：

````markdown
行内 `code`
里面带反引号：``反引号 ` 在里面``
````

围栏代码块要标语言，语言名决定服务端着色的解析器和页面上角标：

````markdown
```python
def f(x):
    return x * 2
```
````

输出是 `<div class="language-python highlight"><pre><code>…</code></pre></div>`，语法高亮由服务端 Pygments 完成，`language-python` 这个类同时被样式表和后台的「复制」按钮使用。

写 `text` 或干脆不写语言时，输出 `language-text`，不做着色。写了渲染器不认识的别名（比如 `foobar`）也退化成 `language-text`，不会报错。常用的 `python`、`bash`、`javascript`、`html`、`css`、`json`、`sql`、`yaml`、`diff`、`text` 都有对应解析器。

代码块里的 `$x$`、`\begin{pmatrix}`、`<div>` 都原样保留，公式识别和 Markdown 语法都会跳过围栏块。

---

## 六、引用与提示块

`markdown.extensions.admonition` 提供提示块，类型名会变成 class：

````markdown
!!! note "可选的标题"
    正文要缩进四个空格。

!!! tip "小技巧"
    也可以不写标题。

!!! warning "注意"
    - 列表
    - 也能放

!!! danger "危险"
!!! info "说明"
````

输出 `<div class="admonition note"><p class="admonition-title">可选的标题</p>…</div>`，类型就是 class 名。样式表里做了 `note`、`tip`、`warning`、`danger`、`info` 五种配色，写别的名字会得到没有配色的默认样式。

标题省略时自动用类型名的英文首字母大写（`!!! note` → 标题显示 `Note`），中文站里显式写标题更好看。

另一种写法来自 `pymdownx.blocks.admonition`：`/// note | 标题` 起头、`///` 收尾，正文不缩进，输出同样的 `<div class="admonition note">`。日常写作按上面的 `!!!` 来，少一行收尾。

提示块内部可以放列表、代码块、表格、行内公式，块级公式需要再缩进四格：

````markdown
!!! warning "别在 SQLite 里做"
    正文一段。

    ```python
    print("代码块缩进四格")
    ```
````

---

## 七、折叠

````markdown
??? note "点开看细节"
    默认收起。

???+ tip "默认展开"
    加号表示初始展开。
````

输出 `<details class="note"><summary>点开看细节</summary>…</details>`，`???+` 的会带 `open` 属性。类型名同样是 class（`note`、`tip`、`warning`…），只用于配色，不改变开合。

另一种写法来自 `pymdownx.blocks.details`：`/// details | 标题` 起头、`///` 收尾，正文不再缩进。它输出的 `<details>` 不带类型 class，拿不到配色，所以只在正文本来就缩进得很深时当备选。

折叠块里放公式时，行内公式直接写，块级公式同样缩进四格：

````markdown
??? tip "推导过程"
    行内 $\frac{a}{b}$ 这样写。

    $$\sum_{i=1}^{n} a_i$$
````

---

## 八、脚注

````markdown
正文里引用一次[^1]，再引用一次[^note]。

[^1]: 第一条注释，可以带 `代码`。
[^note]: 第二条，名字随意，编号按出现顺序排。
````

输出 `<sup id="fnref:1"><a class="footnote-ref" href="#fn:1">1</a></sup>`，文末生成 `<div class="footnote"><hr><ol>…`，每条末尾有 `↩` 回链（`class="footnote-backref"`，`title` 是「回到正文第 N 条引用」）。脚注编号只看出现顺序，跟尖括号里写的名字无关。脚注正文里可以放行内公式和行内代码。

---

## 九、定义列表与缩写

````markdown
CPU
:   中央处理器，负责解释指令。

    定义也可以有多段。

GPU
:   图形处理器。

*[CPU]: Central Processing Unit
*[GPU]: Graphics Processing Unit

页面上出现的 CPU 与 GPU 会自动展开成缩写。
````

定义列表输出 `<dl><dt>…<dd>…`，冒号后缩进四个空格是定义内容，多段之间空一行。缩写声明写在正文任何位置都生效，全篇同名的词都会输出 `<abbr title="…">`，鼠标悬停显示全称，样式表里带虚线下划线。多个缩写各占一行，连续写即可。

---

## 十、数学公式

数学走 `pymdownx.arithmatex`（`generic` 模式）加一层块级预处理，最终由 `latex2mathml` 转成 MathML。

### 四种定界符

| 位置 | 写法 | 输出 |
| :--- | :--- | :--- |
| 行内 | `$a^2+b^2=c^2$` | `<span class="math math--inline"><math display="inline">` |
| 行内 | `\(a^2+b^2=c^2\)` | 同上 |
| 块级 | `$$ … $$` 独占一段 | `<div class="math math--block"><math display="block">` |
| 块级 | `\[ … \]` 独占一段 | 同上 |

块级公式还有一种省略定界符的写法：把 `\begin{pmatrix} … \end{pmatrix}` 这类环境整段独占一行，也会被识别成块级公式。

块级公式要独占一行或一段。写成 `公式 $$x^2$$ 出现在句子中间` 时，渲染结果是把段落切断成「公式」+ 独立的块级公式 + 「出现在句子中间」，看起来像排版事故。句子中间用行内的 `$…$`。

### 为什么是 MathML

服务端把 LaTeX 转成 `<math>` 标记，页面里不带任何公式 JS，也不加载 KaTeX 的字库：

- 断网、内网部署、禁 JS 的环境公式照样显示；
- 公式是结构化标记，屏幕阅读器能读出分式、上下标、矩阵的行列；
- RSS 的 `content:encoded` 里也是同一份 MathML（CDATA 包裹），订阅端拿到的是结构化数学而不是 `$$…$$` 原文；
- 渲染后的标签带 `data-tex="…"`，保留规范化的 TeX 源码，方便复制回 LaTeX 编辑。

现代浏览器（Chrome 109+、Safari、Firefox）原生支持 MathML Core，不需要 polyfill。

### 转义与边界情况

| 想写 | 写法 | 说明 |
| :--- | :--- | :--- |
| 字面美元符 | `\$` | 输出 `$` |
| 金额 | `$5 到 $10` | 开了 `smart_dollar`，前后不配对的 `$` 不当公式 |
| 带空格的公式 | `$ x $` | 不识别，当作字面文本 |
| 代码块里的公式 | 直接写 | 围栏块内的 `$` 一律不当公式 |
| 行内代码里的公式 | `` `$x$` `` | 同上，原样输出 |
| 坏公式 | `$\frac{1}{$` | 降级为 `<code class="math-error" title="公式解析失败：…">`，不抛异常，页面其余部分正常 |

### 常用写法

| 需要什么 | 写法 | 渲染结果 |
| :--- | :--- | :--- |
| 分式 | `\frac{分子}{分母}` | 上下叠放、中间一条横线 |
| 根号 | `\sqrt{x}`、`\sqrt[3]{x}` | 根号；带方括号时根指数写在左上 |
| 上下标 | `x_i^2`、`a_{i,j}` | 多字符内容加大括号，否则只取第一个字符 |
| 希腊字母 | `\alpha` `\beta` `\lambda` `\pi` `\sigma` `\theta` | 小写照写；大写用 `\Delta` `\Omega` |
| 求和 | `\sum_{i=1}^{n} a_i` | 上下限排在求和号上下 |
| 连乘 | `\prod_{i=1}^{n} a_i` | 同上，符号是 ∏ |
| 积分 | `\int_0^1 f(x)\,\mathrm{d}x` | 上下限排在积分号右侧；`\,` 是一个细空格 |
| 二重积分 | `\iint_{D} f\,\mathrm{d}x\mathrm{d}y` | 双积分号 |
| 极限 | `\lim_{x \to 0} \frac{\sin x}{x}` | `lim` 保持正体，条件排在右下角 |
| 矩阵 | `\begin{pmatrix} a & b \\ c & d \end{pmatrix}` | 圆括号；`bmatrix` 方括号、`vmatrix` 竖线 |
| 多行对齐 | `\begin{aligned} … \end{aligned}`，`&` 对齐、`\\` 换行 | 输出 `mtable`，按 `&` 分列左右对齐 |
| 分段函数 | `\begin{cases} … \end{cases}` | 左大括号 + 两列，第二列放条件 |
| 公式内文字 | `\text{，其中 }` | 输出 `<mtext>`，中文可用 |
| 范数 | `\lVert x \rVert` | 双竖线；`\|x\|` 也能用 |
| 向量 | `\vec{v}`、`\hat{q}`、`\overline{x}` | 箭头 / 帽子 / 上横线 |
| 集合与关系 | `\in` `\subset` `\mid` `\le` `\ne` `\to` `\infty` | 换成对应数学符号 |
| 空心字母 | `\mathbb{R}` `\mathcal{L}` `\mathcal{O}` | ℝ / 花体 L / 花体 O |

块级例子，分式与求和：

````markdown
$$
S(q, D) = \sum_{i=1}^{N} \frac{q \cdot d_i}{\lVert q\rVert\,\lVert d_i\rVert}
$$
````

矩阵：

````markdown
$$
D = \begin{pmatrix}
d_{11} & d_{12} & \cdots & d_{1k} \\
d_{21} & d_{22} & \cdots & d_{2k} \\
\vdots & \vdots & \ddots & \vdots \\
d_{N1} & d_{N2} & \cdots & d_{Nk}
\end{pmatrix}
$$
````

多行对齐：

````markdown
$$
\begin{aligned}
S(q, D) &= \sum_{i=1}^{N} \frac{q \cdot d_i}{\lVert q\rVert\,\lVert d_i\rVert} \\
        &= \frac{1}{\lVert q\rVert} \sum_{i=1}^{N} \hat{q} \cdot \hat{d}_i
\end{aligned}
$$
````

分段函数：

````markdown
$$
f(n) = \begin{cases}
n/2 & n \text{ 为偶数} \\
3n+1 & n \text{ 为奇数}
\end{cases}
$$
````

`aligned`、`align`、`align*`、`gathered`、`gather`、`alignedat`、`eqnarray` 这几个环境在渲染前会被统一换成 `align*`：`latex2mathml` 不认 amsmath 的原始环境名，直接写 `aligned` 会得到字面的 `&` 和没有列结构的文本。写 `aligned` 就行，不用记这个替换。

两个排版细节：函数名（`\sin`、`\cos`、`\log`）后面紧跟变量时中间没有空隙，`\cos\theta` 会显示成「cosθ」，需要空隙时写 `\cos\,\theta` 或 `\cos(\theta)`；两个范数挨在一起时同理，`\lVert q\rVert\lVert d\rVert` 看着像四根竖线，中间补一个 `\,`。

### 不支持的写法

| 写法 | 实际结果 |
| :--- | :--- |
| `\require{AMScd}` 等 KaTeX 宏包加载 | 命令名会当成普通字母排进公式，页面上出现字面的 `\require` |
| TikZ `\begin{tikzpicture}` | 环境名与 `\draw` 会变成字面文本，不会画图 |
| `\begin{equation}` 的自动编号 | 内容能渲染，**不生成 (1)(2) 编号**；要编号就自己写 `\tag{1}` |
| `\begin{align}` 的行号 | 环境会被换成 `align*`，同样没有编号 |
| `\mathds{1}` | 能出 1，但不会变成空心体；用 `\mathbb{1}` |
| `\arg\max` | `\arg` 不是已知命令，会以字面文本出现；写 `\operatorname{arg\,max}` |

想确认某个命令能不能用，最快的办法是把它贴进后台预览：预览走的也是这套渲染器，认不出来时会出现字面的反斜杠命令或者 `.math-error` 红框。

### 附带的效果

- 块级公式居中，超宽时可横向滚动，不撑破版心；
- 深色模式下公式跟随正文颜色（`currentColor`）；
- 打印时块级公式不裁切；
- 公式的 `data-tex` 里是规范化之后的 TeX（`aligned` 已经变成 `align*`），从页面复制的源码和原文可能差一个环境名。

---

## 十一、行内 HTML 与转义

文章内容只来自后台管理员，渲染器不做 HTML 白名单清洗，原生标签会原样输出。

````markdown
行内 <kbd>Ctrl</kbd> + <kbd>S</kbd> 保存。
<span style="color: #b34527">带颜色的文字</span>
A & B，小于号写成 &lt;

<figure>
<img src="/uploads/demo-cover-1.svg" alt="图注用的替代文字">
<figcaption>图注文字</figcaption>
</figure>

<div class="note-box" markdown="1">
**这里的 Markdown 会被解析**
</div>
````

`<kbd>`、`<figure>`、`<figcaption>`、`<br>` 之类的标签都能直接用，`<figure>` 里的图片同样会被补上 `loading="lazy"`。外层标签加了 `markdown="1"` 时，里面的 Markdown 继续解析（`md_in_html`）；不加就整段当 HTML 处理。

需要转义的字符用反斜杠，转义后输出字面字符：

````markdown
\* 不是斜体
\_ 不是下标
\# 不是标题
\\ 输出一个反斜杠
````

正文里的 `&`、`<`、`>` 由渲染器自动转义成实体，手写 `&amp;` 也行。

`attr_list` 还能给行内元素、标题、段落挂属性：

````markdown
## 带 id 的标题 {#custom-id .cls}

*强调*{: .hl }

这一段有单独的类名。
{: .lead }
````

标题的 `{…}` 会覆盖自动生成的 `id`。段落属性行写在段落下面一行，属性生效，但会在段落末尾留一个 `<br>`（`nl2br` 的副作用，见下一节）。

---

## 十二、已知限制

1. 块级公式必须独占一行或一段；句子中间写 `$$…$$` 会把段落切断成三块。
2. `$ x $` 这种两侧带空格的写法不识别成公式，`$` 与公式之间不留空格。
3. 段落级 `attr_list`（`{: .lead }` 单独一行）会在段落末尾多一个 `<br>`，视觉上多一行间距；能不用就不用，需要类名时套一层 `<div>`。
4. `h1` 与 `h4`—`h6` 不带锚点链接，只有 `h2`、`h3` 加。目录也只看 2-3 级。
5. 同名标题的第二个开始 `id` 加 `_1`、`_2` 后缀，手工链接到重复标题时要带上后缀。
6. 不认识的代码块语言退化成 `language-text`，不报错也不着色。
7. 提示块不写标题时，标题显示类型名的英文（`Note`、`Tip`）。
8. 数学不支持 `\require` 宏包加载、TikZ 绘图，也不产出 `equation` / `align` 的公式编号。
9. 数学渲染失败不抛异常，页面上是一个带 `math-error` 类的代码块，标题里有失败原因。
10. 站内搜索的正文索引取的是 Markdown 原文而不是渲染结果，检索 `\frac` 这类命令能搜到，搜「分式」搜不到。
11. 不做排版替换：`--`、`...`、`(c)` 保持原样，弯引号要自己打。

---

## 十三、完整示例文章（复制即用）

下面这份粘进后台就能发，覆盖了公式、表格、代码、提示块、折叠、脚注、任务列表、定义列表、缩写：

````markdown
## 先说结论

单机三万篇以内，暴力扫描加归一化就够了，加向量检索的收益主要在「语义也能搜到」上。

## 打分公式

查询向量 $q$ 与文章向量 $d_i$ 的余弦相似度：

$$
S(q, D) = \sum_{i=1}^{N} \frac{q \cdot d_i}{\lVert q\rVert\,\lVert d_i\rVert}
$$

把归一化提前到入库时做，查询就只剩一次点积：

$$
\begin{aligned}
S(q, D) &= \frac{1}{\lVert q\rVert} \sum_{i=1}^{N} \hat{q} \cdot \hat{d}_i \\
        &= \hat{q} \cdot \left( \sum_{i=1}^{N} \hat{d}_i \right)
\end{aligned}
$$

## 三种实现

| 方案 | 查询耗时（N=5 000） | 内存 | 召回率 |
| :--- | ---: | ---: | :---: |
| 暴力扫描 | 46 ms | 38 MB | 100% |
| 倒排候选 + 余弦重排 | 7 ms | 52 MB | 约 92% |
| HNSW 近似 | 0.9 ms | 96 MB | 约 88% |

!!! note "召回率的算法"
    以暴力扫描的前 10 条为基准，看近似方案命中了几个，再对两百条查询取平均。

!!! warning "别在 SQLite 里做"
    SQLite 没有向量类型，把 JSON 存进 TEXT 再逐行 `json_extract` 会慢十倍以上[^1]。

## 入库脚本

```python
import numpy as np

def normalize(mat):
    return mat / np.linalg.norm(mat, axis=1, keepdims=True)
```

??? tip "归一化为什么要按行做"
    `axis=1` 是对每一行求模长，`keepdims=True` 保住二维形状，广播时才不会错位。

## 术语

HNSW
:   分层可导航小世界图，一种近似最近邻索引。

召回率
:   近似结果里真正该出现的前 K 条，占暴力结果前 K 条的比例。

*[HNSW]: Hierarchical Navigable Small World

## 待办

- [x] 跑通暴力扫描基线
- [ ] 用 HNSW 对比召回率
- [ ] 决定要不要上线

[^1]: 实测：三千条 768 维向量放进表里 `ORDER BY` 一次 1.4 秒，换成内存里的 NumPy 数组是 41 毫秒。
````
