# 荔园寻物通 · AI 批量生图资产清单与提示词指南

> **设计定位**：深圳大学校园公共服务工具（克制、自然、低噪声、高辨识度）。  
> **视觉红线**：严禁 3D 玻璃拟态、高饱和渐变、霓虹发光、油腻写实、复杂场景与无关装饰元素；全套素材保持同一套「扁平极简几何 / 细线插画」视觉语言，与重构后的前端界面（画布 `#F6F6F4`、纯白 `#FFFFFF`、深墨 `#18181B`、深大绿 `#176942`、荔枝红 `#B83B3E`）无缝融合。

---

## 一、全局风格锁定参数（批量生图前必读）

为防止不同批次生成结果风格割裂，建议在生图工具（Recraft V3 / Ideogram / Flux / Midjourney / 即梦）中统一以下约束：

- **推荐工具分工**：
  - **Logo / 图标 / 线性占位图**：优先 **Recraft V3（Vector Art / Flat Illustration）** 或 **Ideogram**，支持直接出干净矢量感与纯色背景。
  - **校园建筑极简线条 / 分享封面**：**Flux / Midjourney v6**（加 `--style raw` 降 AI 味）。
- **统一色板（Color Palette）**：
  - 主色（深大绿）：`#176942`
  - 点缀色（荔枝红，仅占画面 ≤ 15%）：`#B83B3E`
  - 线条/深墨色：`#18181B` 或 `#3F3F46`
  - 统一浅灰底（用于卡片无图占位）：`#F2F2EE`
  - 纯白底（用于 Logo / 空状态）：`#FFFFFF`
- **通用负向提示词（Negative Prompt，所有批次均附加）**：
  ```text
  3D render, glassmorphism, glossy, neon glow, gradient background, drop shadow, photorealistic, cluttered details, busy background, text, watermark, signature, low contrast, blurry, cartoon mascot, anime style, overly cute, bokeh
  ```

---

## 二、待生成资产总清单（共 14 项）

所有文件生成并裁剪后统一放入 `frontend/public/assets/`（或 `project/assets/`），推荐最终转为 **WebP / SVG** 以兼顾 3Mbps 带宽。

| 编号 | 优先级 | 文件名（存放路径） | 用途与页面位置 | 建议尺寸 / 比例 | 背景要求 |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **A01** | P0 | `frontend/public/assets/logo-mark.png`（建议矢量化为 `.svg`） | 左上角顶栏品牌图标（28×28px 渲染） | `512×512` (1:1) | 纯白或透明 |
| **A02** | P0 | `frontend/public/assets/favicon.png` | 浏览器标签页 Favicon / 桌面快捷图标 | `512×512` (1:1) | 深大绿 `#176942` 实底 |
| **A03** | P0 | `frontend/public/assets/og-cover.png` | 微信/链接分享预览卡片图 | `1200×630` (1.91:1) | 暖灰 `#F6F6F4` |
| **B01** | P1 | `frontend/public/assets/cat-electronics.webp` | 卡片无图占位：电子数码（手机/耳机/电脑） | `800×600` (4:3) | 浅灰 `#F2F2EE` |
| **B02** | P1 | `frontend/public/assets/cat-cards.webp` | 卡片无图占位：校园卡与证件（抽象卡套） | `800×600` (4:3) | 浅灰 `#F2F2EE` |
| **B03** | P1 | `frontend/public/assets/cat-umbrella.webp` | 卡片无图占位：雨伞与水杯日用 | `800×600` (4:3) | 浅灰 `#F2F2EE` |
| **B04** | P1 | `frontend/public/assets/cat-bag.webp` | 卡片无图占位：箱包与钥匙 | `800×600` (4:3) | 浅灰 `#F2F2EE` |
| **B05** | P1 | `frontend/public/assets/cat-books.webp` | 卡片无图占位：书籍与文具 | `800×600` (4:3) | 浅灰 `#F2F2EE` |
| **B06** | P1 | `frontend/public/assets/cat-wearables.webp` | 卡片无图占位：眼镜与服饰 | `800×600` (4:3) | 浅灰 `#F2F2EE` |
| **B07** | P1 | `frontend/public/assets/cat-other.webp` | 卡片无图占位：其他物品通用兜底 | `800×600` (4:3) | 浅灰 `#F2F2EE` |
| **C01** | P2 | `frontend/public/assets/empty-search.webp` | 物品大厅 / 首页搜索无结果空状态 | `600×400` (3:2) | 纯白 `#FFFFFF` |
| **C02** | P2 | `frontend/public/assets/empty-claims.webp` | 认领中心暂无申请空状态 | `600×400` (3:2) | 纯白 `#FFFFFF` |
| **C03** | P2 | `frontend/public/assets/state-receipt.webp` | 失物/拾物登记成功回执微插画 | `400×400` (1:1) | 纯白 `#FFFFFF` |
| **C04** | P2 | `frontend/public/assets/campus-lineart.webp` | 门禁页 / 关于区极简校园建筑线条装饰 | `1200×400` (3:1) | 暖灰 `#F6F6F4` |

---

## 三、分项生图提示词（可直接复制批量生成）

### P0：品牌标识（3 项）

#### A01 · 左上角品牌图标（`logo-mark`）
- **设计要点**：28px 小尺寸必须清晰，不能有细碎纹理；把「荔枝果实 + 叶片 + 放大镜/定位点」抽象成 2–3 笔极简几何图形。
- **中文提示词**：
  > 极简扁平矢量 App 图标，深大校园失物招领品牌标志，将一颗几何化的荔枝与一片简约绿叶抽象组合，点缀极小的定位圆点，纯色平涂，深森林绿 #176942 为主色，砖红 #B83B3E 局部点缀，纯白背景，瑞士现代主义平面设计风格，粗细均匀，无阴影无渐变无文字，居中留白充足。
- **English Prompt**：
  ```text
  Minimalist flat vector logo mark for a university lost-and-found service, abstract geometric lychee fruit paired with a single clean leaf forming a subtle location pin silhouette, Swiss graphic design style, solid flat colors only, deep forest green (#176942) and muted crimson (#B83B3E) accent, pure white background (#FFFFFF), clean bold shapes legible at 24px, centered with generous padding, no gradients, no shadows, no text
  ```

#### A02 · 浏览器 Favicon（`favicon`）
- **设计要点**：深绿实底圆角方形，内部纯白单色几何图标，保证在浅色/深色浏览器标签页都清晰。
- **English Prompt**：
  ```text
  Minimalist app favicon icon, solid deep green (#176942) square background with slightly rounded corners, single crisp white geometric lychee leaf and pin mark centered inside, ultra clean vector emblem, Swiss design, high contrast, legible at 16px, flat 2D, no gradients, no drop shadow, no text
  ```

#### A03 · 链接分享封面（`og-cover`）
- **English Prompt**：
  ```text
  Clean institutional editorial banner for a university campus lost-and-found portal, warm light gray background (#F6F6F4), subtle architectural line-art silhouette of modern university library and lychee trees on the right side in thin charcoal lines (#3F3F46) with minimal deep green (#176942) and muted red (#B83B3E) geometric accents, generous clean negative space on the left for typography, flat Swiss editorial illustration, no text, no gradients, no shadows
  ```

---

### P1：无实拍图品类占位图（7 项 · 强烈建议同批次/同种子生成）

> **批量一致性模板（先固定此风格前缀，只替换 `[SUBJECT]`）**：
> ```text
> Minimalist flat editorial spot illustration of [SUBJECT], thin uniform dark charcoal outlines (#3F3F46), restrained flat fills in off-white (#FFFFFF) and subtle deep green (#176942) accent, centered on a solid warm light gray background (#F2F2EE), 4:3 composition with generous breathing room, calm Scandinavian / Japanese institutional utility aesthetic, no gradients, no shadows, no text
> ```

| 编号 | 文件名 | 替换 `[SUBJECT]` 内容 | 中文对照说明 |
| :--- | :--- | :--- | :--- |
| **B01** | `cat-electronics.webp` | `a sleek wireless earphone charging case and a minimalist smartphone side by side` | 无线耳机盒与手机（电子数码） |
| **B02** | `cat-cards.webp` | `a minimalist blank campus ID card in a lanyard holder without any letters or numbers` | 挂绳空白校园卡套（证件卡类，无文字） |
| **B03** | `cat-umbrella.webp` | `a folded compact umbrella and a clean insulated water tumbler` | 折叠雨伞与保温水杯（日用） |
| **B04** | `cat-bag.webp` | `a simple everyday campus backpack and a minimal metal keyring` | 双肩背包与钥匙串（箱包钥匙） |
| **B05** | `cat-books.webp` | `two stacked hardcover textbooks and a simple fountain pen` | 叠放教材与钢笔（书籍文具） |
| **B06** | `cat-wearables.webp` | `a pair of minimalist eyeglasses folded neatly beside a folded cardigan` | 折叠眼镜与针织外套（服饰配饰） |
| **B07** | `cat-other.webp` | `a neat open storage tray with a small geometric parcel box` | 简约收纳托盘与小物件盒（其他兜底） |

---

### P2：空状态与页面微插画（4 项）

#### C01 · 搜索无结果空状态（`empty-search.webp`）
```text
Minimalist flat line-art empty state illustration, a simple open desk tray and a clean magnifying glass resting beside it, thin charcoal lines (#52525B) with one tiny deep green (#176942) accent, centered on pure white background (#FFFFFF), calm institutional utility style, generous negative space, no characters, no text, no gradients, no shadows
```

#### C02 · 暂无认领记录空状态（`empty-claims.webp`）
```text
Minimalist flat line-art empty state illustration, a clean clipboard with a blank checklist and a small resting pen, thin charcoal lines (#52525B) with subtle deep green (#176942) accent, centered on pure white background (#FFFFFF), calm Swiss editorial style, no characters, no text, no gradients, no shadows
```

#### C03 · 登记成功回执微插画（`state-receipt.webp`）
```text
Minimalist flat line-art spot illustration of a clean stamped paper receipt slip with a simple checkmark seal in deep green (#176942), thin charcoal outlines (#3F3F46), centered on pure white background (#FFFFFF), understated institutional design, no text, no gradients, no shadows
```

#### C04 · 校园建筑极简线条装饰（`campus-lineart.webp`）
```text
Ultra-minimalist wide architectural line drawing of a quiet modern university campus library facade with subtle lychee tree branches framing the edges, fine uniform light-gray lines (#A1A1AA) with one tiny muted green (#176942) leaf accent, solid warm light gray background (#F6F6F4), horizontal 3:1 panoramic composition, calm editorial print aesthetic, no text, no shadows, no gradients
```

---

## 四、生成后处理与前端接入规范

### 1. 批量压缩转 WebP（适配 3Mbps 服务器带宽）
生成原图（PNG/JPG）放入临时目录后，可用项目现有虚拟环境的 Pillow 一键转为轻量 WebP（目标单张 ≤ 25 KB）：

```powershell
cd c:\01Works\LiyuanFinder\project
.\.venv\Scripts\python.exe -c "
from pathlib import Path
from PIL import Image

src = Path('frontend/public/assets/raw')
dst = Path('frontend/public/assets')
for p in src.glob('*.*'):
    if p.suffix.lower() not in {'.png', '.jpg', '.jpeg'}: continue
    with Image.open(p) as im:
        im.thumbnail((800, 800), Image.Resampling.LANCZOS)
        out = dst / (p.stem + '.webp')
        im.save(out, format='WEBP', quality=82, method=4)
        print(out.name, f'{out.stat().st_size/1024:.1f} KB')
"
```

### 2. 前端代码对接点（生成完即可直接替换）
- **左上角图标**：[Layout.tsx](file:///c:/01Works/LiyuanFinder/project/frontend/src/app/Layout.tsx) 中的 `<span>荔</span>` 替换为 `<img src="/assets/logo-mark.png" alt="荔园寻物通" className="h-7 w-7 rounded-md object-contain" />`；同时在 [index.html](file:///c:/01Works/LiyuanFinder/project/frontend/index.html) 中加入 `<link rel="icon" href="/assets/favicon.png" />`。
- **卡片无图占位**：[ItemCard.tsx](file:///c:/01Works/LiyuanFinder/project/frontend/src/shared/components/ItemCard.tsx) 中根据 `item.category` 映射到 `/assets/cat-*.webp`（替代当前的 `ImageOff` 图标）。
- **空状态与回执**：分别接入 [ItemsHallPage.tsx](file:///c:/01Works/LiyuanFinder/project/frontend/src/features/items/ItemsHallPage.tsx)、[ClaimCenterPage.tsx](file:///c:/01Works/LiyuanFinder/project/frontend/src/features/claim/ClaimCenterPage.tsx) 与 [RegisterPage.tsx](file:///c:/01Works/LiyuanFinder/project/frontend/src/features/register/RegisterPage.tsx)。

### 3. 人工质检清单（出图后快速筛查）
- [ ] **去文字检查**：确认所有图内无乱码英文/伪汉字；
- [ ] **底色统一**：所有 B01–B07 占位图背景严格一致（`#F2F2EE`），放进三列卡片网格不产生色块边界感；
- [ ] **小尺寸可读性**：`logo-mark` 缩小到 `28×28px` 时轮廓依然清晰不糊成一团；
- [ ] **体积控制**：所有 WebP 占位图与空状态单张 `< 30 KB`。
