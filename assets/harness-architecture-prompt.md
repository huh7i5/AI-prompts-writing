# 自动写作架构图

[中文图](harness-architecture.png) · [English figure](harness-architecture-en.png) · [README](../README.md#harness)

这张图说明三种使用方式。各分图可以单独阅读。图中的纸页、线条和表格只用来展示材料如何传递。

- **a**　[整篇写作](../harness/study.py)展示 `--live` 的主要步骤。紫色回路表示对返修稿再次审读。右端两项是复审后的处理方式，作者需核对最终内容。
- **b**　[本地工作台](../harness/server.py)展示单项任务和分章写作共用的[执行逻辑](../harness/orchestrator.py)。单项任务按设置执行检查和保存记录。
- **c**　[写作技能](../.agents/skills/ai-prompt-writing/SKILL.md)按现有材料和任务选择相应技能。

两张示意图均用内置 image_gen 生成。先绘制英文图，再以英文图为底稿生成中文图。

## 英文原图

```text
Use case: scientific-educational, infographic-diagram. Create a finished, high-resolution research methods figure for the architecture of an AI-assisted scientific writing system, in the precise, sophisticated visual language of a Nature Methods computational methods paper. Original landscape scientific vector schematic, approximately 1.8:1. Pure white background. No overall title or footer or figure number. English. Beautiful restrained typography, carefully spaced Helvetica Neue, legible even at 850px wide. The most important element is a carefully considered model architecture drawing with explicit data flow, parallel modules, and a feedback path. Aim for the fine detail, hierarchy and unpretentious clarity of a genuine technical paper's first figure.

Visual language: very fine graphite outlines and crisp filled arrowheads with air at both ends. Two-dimensional orthographic drawings. Use subtle translucent overlapping scientific paper layers, redacted text strokes, small aligned data matrices, an aligned highlight moving from a source to a claim, miniature fine ruled records, thin bracket connectors and orthogonal arrows. Restrained desaturated teal and icy blue for evidence, pale periwinkle and violet for writing and review, sparse warm rust accent only where the process stops. Dark graphite type directly beside the graphics. No bright colors, no gradients or shadows. Use subtle wash fields for related modules with NO thick outlines. Panels are separated by white gutters and a very subtle thin gray horizontal rule only. No cards, no UI, no borders around the figure, no emoji, no 3D, no cartoon, no pixel art, no mascots, no robots, no people, no scenes, no tools or desks, no journal branding or logos. No invented numerical data. All text should be precisely spelled, in sentence case. Do not print any instructions or extra text.

Layout: three lettered panels. Dominant full-width top panel a, below it two smaller half-width panels b and c. Put bold lowercase a b c as small plain black letters at their upper left corners, not in circles. Each panel heading sits just to the right of its letter. Use exactly these headings and labels (no quotation marks printed).

a   Full study
One dominant flow occupying the top 57% of the canvas. Flow LEFT TO RIGHT in this exact order:
At far left, three vertically aligned miniature inputs labelled "Question", "Sources", "Data (optional)" converge with a clean brace into the first module "Evidence check". Show the evidence as staggered teal document fragments with one line highlighted in turquoise, a small table grid and thin evidence-to-line alignment marks. An orange dashed line with a downward-pointing arrow leaves the underside of Evidence check to the small orange label "Missing evidence" and stops there. The normal horizontal black arrow points right to "Draft" represented by an elegant manuscript page with matching turquoise-highlighted sentences. Then right to "Independent review" represented by a pale lilac annotated manuscript with a source excerpt connected precisely to a passage. Then right to "Revision" represented by a corrected page with two violet editing marks. From Revision draw ONE separate thin violet feedback arc ABOVE these two pages returning LEFT with an arrowhead pointing to Independent review, labelled "Recheck". The output after review branches on the far right into two distinct clearly separated terminal states, "Author review" in dark teal on top and "Unresolved conflict" in rust below. Do not draw further arrows after either outcome. Keep the recheck arc clear of the text. Use scientific manuscript miniatures with elegant thin leader lines and type, not big flowchart boxes.

b   Local workbench
Lower left panel. Compact two-stream module architecture. At left, two paths labelled "Single task" and "Chapter writing", with simple stacked page and chapter-strip representations, merge with fine orthogonal arrow lines into one central pale blue "Task runner". A short arrow to paired thin-lined pastel layers at right labelled "Local checks" and "Run records". Show the two paths merging, never connected in series.

c   Agent skills
Lower right panel. A restrained, precise one-to-four branching diagram. At left, a compact violet branching junction, with label "Skill router". A single stem splits into FOUR horizontal arrows to four right-hand rows. Each row has a tiny distinct technical glyph and one neatly left-aligned label. From top to bottom: "Literature", "Study design", "Drafting", "Manuscript review". Do not connect the four rows to each other. Maintain equal row spacing.

Professional dense but readable scientific linework and balanced negative space, consistent text scales, sharp black type, aligned baselines, all three panels fill the page without wasted margins. No extra annotations.
```

## 中文标注

```text
Use case: text-localization.
Localize this exact English technical methods figure for the simplified Chinese edition of the same paper. Replace the English label text ONLY, retaining the original professional Nature Methods architecture diagram exactly. The input is the reference master artwork. Preserve its wide aspect ratio, exact three-panel composition and locations, pure white field, margins, rectangles, colors, linework, page illustrations, fine rules, arrowheads and branching, checks, recheck feedback loop, spacing, font sizes and hierarchy. No extra title, labels, notes or watermark. Keep the small bold lowercase Latin panel letters a, b, c as separate labels at top-left of each panel. Use a crisp, highly legible, professional Simplified Chinese sans-serif with even spacing, such as Source Han Sans. Section headings in bold, other labels medium. Precisely copy each replacement below without the quotation marks. No bilingual labels. White paper background. Maintain the dark high contrast and ensure perfect readability when scaled to 850 px width.
a
"Full study" becomes "整篇写作"
"Question" becomes "研究问题"
"Sources" becomes "文献材料"
"Data (optional)" becomes "数据（可选）" on two lines
"Evidence check" becomes "核对证据"
"Missing evidence" becomes "缺少依据，暂停写作" in the original rust
"Draft" becomes "起草"
"Independent review" becomes "独立审读"
"Revision" becomes "返修"
"Recheck" becomes "复审" above the purple feedback arrow
"Author review" becomes "作者核对"
"Unresolved conflict" becomes "仍有冲突"
b
"Local workbench" becomes "本地工作台"
"Single task" becomes "单项任务"
"Chapter writing" becomes "分章写作"
"Task runner" becomes "任务执行" in the center of the blue box
"Local checks" becomes "本地检查"
"Run records" becomes "运行记录"
Keep the Ch. 1, Ch. 2, Ch. 3 tiny miniature names on the actual illustrated chapter sheets as is.
c
"Agent skills" becomes "写作技能"
"Skill router" becomes "判断写作进度"
"Literature" becomes "选题与文献"
"Study design" becomes "研究设计"
"Drafting" becomes "起草与修改"
"Manuscript review" becomes "审稿与投稿"
Keep every shape and arrow as in the English master. Do not add any text not specified.
```
