# 四阶段规则（执行版）

对照对象永远是**当前已经组合好的衣片**，不是女装基码 160/84。  
顺序锁死：**组合 → 放码 → 袖窿接口 → 面料**。某步失败则保留该步当前片，不整单作废。

成品目标：胸围 ≈ 净胸 + \(E\)；腰围至少 ≈ 净腰 + \(E\)；领围 ≈ 净颈 + 2.5 cm（立领 / 堆领 / 褶领不改领口）。  
对照的是**当前衣片**，不是女装 160/84、也不是男装 175/92 再叠一层女→男原型。

**女装** \(E\) 按品类 × 松量档，较宽松取区间上限。衬衫优先看 `selections.silhouette`。

| 档 | 芯片 / slug | T 恤 \(E\) | 衬衫 \(E\) |
|---|---|---|---|
| 贴体 | tight；衬衫 fitted / fitted-x | 1（高弹 -2～4） | 6（4～8） |
| 较贴体 | T 恤 fitted；衬衫 regular / regular-fit | 6（4～8） | 10（8～12） |
| 较宽松 | T 恤 regular；衬衫 relaxed-h / a-line | **18**（10～18 上限） | **18**（12～18 上限） |
| 宽松 | relaxed | 25（20～30） | 25 |
| 大廓形 | oversized | 32（30+） | 32 |

**男装**（`sex=male_general`）：以用户净体为基准。衬衫胸围松量 15～25 cm；**男 T 恤常规 +8 cm**（针织，贴体 15 / 较贴体 18 / 较宽松 20 / 宽松 25 仍给明确选了这些档的）。领围 +2.5 cm；肩宽跟用户测量对当前衣片。T 恤袖长按原袖/衣身比迁移，不用测量袖长。

需要写死松量时，recipe 设 `"chest_ease_cm"`。旧字段 `"ease_cm"` 只给 GBT 退出路径用，不覆盖这张表。

---

## 1. Composition（组合）

只换片或改线，不在这一步按人体放大缩小。

| | T 恤 | 衬衫 |
|---|---|---|
| 可改 | 领口、袖、衣长 | 廓形、领、门襟、袖、袖口、衣长 |
| 耦合 | set-in / puff / bell / regular 只换袖；raglan / batwing 衣身+袖；flutter 换衣身去袖 | 领或门襟整换衣身+侧片+领+门襟+育克 |
| 局部 | crew / V / boat 改领边；polo / 高领 / 堆领换衣身 | 廓形只 morph 左右侧缝（cut+sew），锁袖窿接点和下摆 y |
| 失败 | 该步保留当前片 | 同左；袖变成细条则退回换袖前 |

换完的衣身成为后续步骤的 host。袖永远对**当前**衣身，不对换片前的旧衣身。

---

## 2. Grading（结构点放码）

系数来自「目标成品 / 当前衣片」，不是 \(n/34\)、\(\ell/58\)。

\[
s_x=\mathrm{clamp}_{0.75}^{1.55}\frac{(c+E)\times 10}{C_{\mathrm{now}}},\quad
s_{\mathrm{neck}}=\mathrm{clamp}_{0.80}^{1.35}\frac{(n+2.5)\times 10}{N_{\mathrm{now}}}
\]

测不到领口时 \(s_{\mathrm{neck}}=s_x\)。衣长：有背长（后领中→腰）则把该段放到测量值；否则保持当前片 × 衣长选项（short 0.92 / regular 1 / long 1.10）。recipe 可再设 `"length_delta_cm"`，只加在胸围线以下。

**联动** 领圈、肩线、袖窿是一条链，不能只缩放领窝中心。

- 胸围线以下：只走 \(s_x\)、衣长。
- **肩轭**（肩点到肩点的顶边 + 胸围线以上的中部，含深 V）：整块按 \(s_{\mathrm{neck}}\) 绕领心缩放。肩点跟领口一起动。
- \(s_{\mathrm{shld}}=s_{\mathrm{neck}}\)，胸围线以上外侧从 \(s_x\) 过渡到肩系数。
- \(s_{\mathrm{ah}}=s_x\)（**仅衬衫**）。腋下点跟胸围收放；外侧袖窿再乘 \(1+0.28(s_{\mathrm{ah}}-1)\)，并下沉 \(0.16H(s_{\mathrm{ah}}-1)\)。
- **T 恤针织** \(s_{\mathrm{ah}}=1\)：不加深袖窿。袖山压到 \(\approx 0.48D\) 去贴袖窿弧；袖长 = 原袖长 \(\times H_{\mathrm{new}}/H_{\mathrm{old}}\)，只加在袖肥线以下，不整片拉袖山。
- 领附件（领面、领座、领条）乘同一个 \(s_{\mathrm{neck}}\)。

门襟不跟胸围横向拉。高领 / 堆领 / 褶领跳过领口缩放。开领前领深不超过衣片高的 18%，过深只抬高止口/领窝，袖窿不动。

---

## 3. Armhole（袖–袖窿）

先让衣身袖窿成为真值，再改袖。衬衫袖长对照**检索到的袖片**，不是 58 cm 基码；T 恤不用测量袖长。

\[
s_{\mathrm{slv}}^{\mathrm{shirt}}=\mathrm{clamp}_{0.55}^{1.80}\frac{\ell_{\mathrm{user}}\times 10}{L_{\mathrm{piece}}},\quad
s_{\mathrm{slv}}^{\mathrm{knit}}=\mathrm{clamp}_{0.55}^{1.80}\frac{H_{\mathrm{body}}^{\mathrm{new}}}{H_{\mathrm{body}}^{\mathrm{old}}}
\]

\(L_{\mathrm{piece}}\) 是当前袖片（放码并按袖窿对完宽度之后）的长度。\(H_{\mathrm{body}}\) 是前后衣身高度。有袖口时袖片对到袖口接缝，袖口再跟袖口宽。

| | T 恤针织 | 衬衫梭织 |
|---|---|---|
| 袖山 / 袖肥 | \(H_{\mathrm{cap}}\approx 0.48D\)；袖肥由前后袖窿弧反算，且 \(\ge\) 上臂围 + \(0.5E\)（最少 +4 cm） | 袖肥 \(\max\big(0.55(A_f+A_b),\;u+0.5E\big)\)；不 morph 袖山 |
| 袖长 | 加在袖肥线以下，总长 \(\approx L_{\mathrm{piece}}\times s_{\mathrm{slv}}^{\mathrm{knit}}\) | 对完袖窿宽度后，只纵向拉到 \(\ell_{\mathrm{user}}\) |
| 跳过 | raglan / batwing / flutter：袖跟衣身 \(s_x\)，长度走衣身高度比 | puff / flutter：宽度可跟衣身，长度仍走 \(s_{\mathrm{slv}}^{\mathrm{shirt}}\) |
| 失败 | 保留当前袖 | 缩成细条则回退 |

---

## 4. Fabric（面料）

面料**不换片**。只在前三步完成后再乘缩水：

\[
s_{\mathrm{sh}}=\frac{1}{1-\rho}
\]

| \(\rho\) | \(s_{\mathrm{sh}}\) | T 恤 | 衬衫 |
|---|---|---|---|
| 0.08 | 1.087 | tencel-cotton, stretch jersey, rib knit | tencel-cotton |
| 0.04 | 1.042 | cotton jersey, heavy cotton, terry, slub cotton | slub cotton |
| 0.025 | 1.026 | 其余 T 恤面料 | — |
| 0 | 1 | cooling fiber（涤纶冰感） | 其余衬衫面料 |

缩水是预放，让成衣水洗后回到第 2 步的胸围/领围目标。没有选中缩水面料则 \(s_{\mathrm{sh}}=1\)。

---

退出这条规则、改回旧 GBT 比：recipe 里设 `"grade_target": "gbt_ratio"`。
