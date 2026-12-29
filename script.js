// PatternMate Minimalist CHI 2027 Project Page

const SWATCHES = Array.from({ length: 12 }, (_, i) => `assets/mosaic/swatch-${String(i + 1).padStart(2, '0')}.svg`);

const FIELD_STUDY_ITEMS = [
  { src: 'assets/field_study/siteA_sheet.jpg', site: 'Site A · Wool Mill', title: 'Handwritten Wool-Blending Sheet' },
  { src: 'assets/field_study/siteA_raw.jpg', site: 'Site A · Wool Mill', title: 'Raw Fiber Dyeing Vat' },
  { src: 'assets/field_study/siteA_dye.jpg', site: 'Site A · Wool Mill', title: 'Wet Finishing & Dyeing Floor' },
  { src: 'assets/field_study/siteA_touch.jpg', site: 'Site A · Wool Mill', title: 'Manual Tactile Fabric Inspection' },
  { src: 'assets/field_study/siteB_craft.jpg', site: 'Site B · Apparel Factory', title: 'Heritage Tie-Dye Craft Samples' },
  { src: 'assets/field_study/siteB_sample.jpg', site: 'Site B · Apparel Factory', title: 'Showroom Sample Review' },
  { src: 'assets/field_study/siteB_pattern.jpg', site: 'Site B · Apparel Factory', title: 'Pattern Table & Pressing Station' },
  { src: 'assets/field_study/siteB_pleat.jpg', site: 'Site B · Apparel Factory', title: 'Manual Radial Paper Pleat Mold' },
  { src: 'assets/field_study/siteC_workshop.jpg', site: 'Site C · OEM Workshop', title: 'Small-Batch OEM Sewing Floor' },
  { src: 'assets/field_study/siteB_machine.jpg', site: 'Site B · Apparel Factory', title: 'Industrial Pleating Machinery' },
  { src: 'assets/field_study/siteD_prints.jpg', site: 'Site D · Textile Market', title: 'Printed Fabric & Dress Samples' },
  { src: 'assets/field_study/siteD_wall.jpg', site: 'Site D · Textile Market', title: 'Wholesale Swatch-Card Wall' },
  { src: 'assets/field_study/siteD_swatches.jpg', site: 'Site D · Textile Market', title: 'Textured Knit Swatch Cards' },
  { src: 'assets/field_study/siteD_specs.jpg', site: 'Site D · Textile Market', title: 'Functional Performance Spec Icons' },
];

const USER_PATTERN_ITEMS = Array.from({ length: 24 }, (_, i) => {
  const num = String(i + 1).padStart(2, '0');
  return {
    id: `Case ${num}`,
    garment: `assets/user_patterns/garment_${num}.jpg`,
    dxf: `assets/user_patterns/dxf_${num}.jpg`,
    swatch: SWATCHES[i % SWATCHES.length],
  };
});

// Populate subtle mosaic dividers
document.querySelectorAll('.mosaic-divider').forEach((el) => {
  SWATCHES.forEach((src) => {
    const img = document.createElement('img');
    img.src = src;
    img.alt = '';
    img.setAttribute('aria-hidden', 'true');
    el.appendChild(img);
  });
});

// Animated Light-Yellow Pixel-Mosaic Topbar Canvas
(function initTopbarMosaic() {
  const canvas = document.getElementById('topbar-mosaic');
  const topbar = document.getElementById('topbar');
  if (!canvas || !topbar) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  // Match PatternMate's 2x2 brand mosaic scale (10px square tiles + 1.5px crisp grid gap)
  const TILE = 10;
  const GAP = 2;
  const STEP = TILE + GAP;
  // Native warm-yellow / butter / saffron / champagne RGB palette
  const PALETTE = [
    [243, 193, 62],   // #F3C13E signature saffron gold
    [250, 214, 98],   // #FAD662 warm butter yellow
    [253, 232, 148],  // #FDE894 soft lemon cream
    [196, 193, 124],  // #C4C17C signature olive champagne
    [255, 246, 196],  // #FFF6C4 luminous pale gold
  ];

  let width = 0;
  let height = 0;
  let cols = 0;
  let rows = 0;
  let dpr = 1;
  let cells = [];
  let pointer = { x: -999, y: -999, active: false };
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function hash2d(c, r) {
    const n = Math.sin(c * 127.1 + r * 311.7) * 43758.5453123;
    return n - Math.floor(n);
  }

  function resize() {
    const rect = topbar.getBoundingClientRect();
    width = Math.max(1, Math.ceil(rect.width));
    height = Math.max(1, Math.ceil(rect.height));
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    cols = Math.ceil(width / STEP) + 1;
    rows = Math.ceil(height / STEP) + 1;
    cells = [];
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const s1 = hash2d(c, r);
        const s2 = hash2d(c + 19, r + 47);
        cells.push({
          c,
          r,
          x: c * STEP,
          y: r * STEP,
          phase: s1 * Math.PI * 2,
          speed: 0.9 + s2 * 1.35,
          color: PALETTE[Math.floor(s1 * PALETTE.length) % PALETTE.length],
          checker: (c + r) % 2 === 0,
        });
      }
    }
  }

  function render(now) {
    const t = (now || 0) * 0.0014;
    ctx.clearRect(0, 0, width, height);

    // Subtle warm-ivory base gradient across the full bar
    const grad = ctx.createLinearGradient(0, 0, width, 0);
    grad.addColorStop(0, 'rgba(255, 252, 236, 0.95)');
    grad.addColorStop(0.5, 'rgba(255, 245, 200, 0.92)');
    grad.addColorStop(1, 'rgba(249, 245, 212, 0.95)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, width, height);

    for (let i = 0; i < cells.length; i++) {
      const cell = cells[i];
      // Travelling diagonal mosaic wave + per-tile gentle breathing
      const wave = 0.5 + 0.5 * Math.sin(t * 1.4 - cell.c * 0.16 + cell.r * 0.65);
      const pulse = 0.5 + 0.5 * Math.sin(t * cell.speed + cell.phase);
      let energy = 0.35 * wave + 0.65 * pulse;

      // Interactive cursor shimmer ripple
      if (pointer.active) {
        const dx = cell.x + TILE * 0.5 - pointer.x;
        const dy = cell.y + TILE * 0.5 - pointer.y;
        const dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < 110) {
          energy = Math.min(1, energy + (1 - dist / 110) * 0.55);
        }
      }

      // Alternating mosaic cadence so individual squares stay crisp & distinct
      const baseAlpha = cell.checker ? 0.12 : 0.04;
      const alpha = baseAlpha + Math.pow(energy, 1.45) * (cell.checker ? 0.44 : 0.30);
      const [cr, cg, cb] = cell.color;
      ctx.fillStyle = `rgba(${cr}, ${cg}, ${cb}, ${alpha.toFixed(3)})`;
      ctx.fillRect(cell.x, cell.y, TILE, TILE);
    }

    if (!reduceMotion && !document.hidden) {
      requestAnimationFrame(render);
    }
  }

  topbar.addEventListener('mousemove', (e) => {
    const rect = topbar.getBoundingClientRect();
    pointer.x = e.clientX - rect.left;
    pointer.y = e.clientY - rect.top;
    pointer.active = true;
  });
  topbar.addEventListener('mouseleave', () => {
    pointer.active = false;
  });
  window.addEventListener('resize', () => {
    resize();
    if (reduceMotion) render(0);
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && !reduceMotion) requestAnimationFrame(render);
  });

  resize();
  requestAnimationFrame(render);
})();

// Lightbox
const lightbox = document.getElementById('lightbox');
const lightboxImg = document.getElementById('lightbox-img');
const lightboxCap = document.getElementById('lightbox-caption');

function openLightbox(src, caption) {
  lightboxImg.src = src;
  lightboxCap.textContent = caption || '';
  lightbox.classList.add('open');
  document.body.style.overflow = 'hidden';
}

function closeLightbox() {
  lightbox.classList.remove('open');
  document.body.style.overflow = '';
}

document.getElementById('lightbox-close')?.addEventListener('click', closeLightbox);
lightbox?.addEventListener('click', (e) => { if (e.target === lightbox) closeLightbox(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeLightbox(); });
document.querySelectorAll('[data-zoom]').forEach((img) => {
  img.addEventListener('click', () => openLightbox(img.src, img.getAttribute('data-caption') || img.alt));
});

// Field Study Carousel
function buildFieldCard(item, idx) {
  const card = document.createElement('article');
  card.className = 'field-card';
  card.innerHTML = `
    <img class="photo" src="${item.src}" alt="${item.title}" loading="lazy" />
    <div class="field-card-meta">
      <div class="card-kicker">
        <img class="swatch" src="${SWATCHES[idx % SWATCHES.length]}" alt="" aria-hidden="true" />
        <span>${item.site}</span>
      </div>
      <h4 class="field-card-title">${item.title}</h4>
    </div>
  `;
  card.addEventListener('click', () => openLightbox(item.src, `${item.site} — ${item.title}`));
  return card;
}

// User Study Pattern Pair Carousel (Garment + White-BG Black-Line DXF)
function buildPatternCard(item) {
  const card = document.createElement('article');
  card.className = 'pattern-card';
  card.innerHTML = `
    <div class="pattern-pair">
      <img class="pattern-garment" src="${item.garment}" alt="${item.id} garment preview" loading="lazy" />
      <img class="pattern-dxf" src="${item.dxf}" alt="${item.id} 2D DXF pattern" loading="lazy" />
    </div>
    <div class="pattern-card-foot">
      <span class="pattern-id">
        <img class="swatch" src="${item.swatch}" alt="" aria-hidden="true" />
        <span>${item.id}</span>
      </span>
      <span class="pattern-tag">Editable AAMA 2D DXF</span>
    </div>
  `;
  card.addEventListener('click', () => openLightbox(item.dxf, `${item.id} — Generated Editable 2D DXF Pattern`));
  return card;
}

function mountMarquee(trackId, items, builder) {
  const track = document.getElementById(trackId);
  if (!track) return;
  [...items, ...items].forEach((item, i) => track.appendChild(builder(item, i)));
}

mountMarquee('field-marquee', FIELD_STUDY_ITEMS, buildFieldCard);
mountMarquee('pattern-marquee', USER_PATTERN_ITEMS, buildPatternCard);

// Pause & Reverse controls
document.querySelectorAll('[data-toggle-marquee]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const track = document.getElementById(btn.getAttribute('data-toggle-marquee'));
    if (!track) return;
    const paused = track.classList.toggle('paused');
    btn.textContent = paused ? 'Resume' : 'Pause';
  });
});

document.querySelectorAll('[data-reverse-marquee]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const track = document.getElementById(btn.getAttribute('data-reverse-marquee'));
    if (!track) return;
    track.classList.toggle('reverse');
  });
});

// Copy BibTeX button
document.getElementById('copy-bibtex')?.addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  const code = document.getElementById('bibtex-code')?.textContent || '';
  if (!code) return;
  try {
    await navigator.clipboard.writeText(code);
    btn.textContent = 'Copied ✓';
    setTimeout(() => { btn.textContent = 'Copy BibTeX'; }, 1800);
  } catch {
    btn.textContent = 'Select & Copy';
  }
});
