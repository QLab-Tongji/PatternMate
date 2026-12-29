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

// Populate subtle mosaic dividers with wave stagger index
document.querySelectorAll('.mosaic-divider').forEach((el) => {
  SWATCHES.forEach((src, idx) => {
    const img = document.createElement('img');
    img.src = src;
    img.alt = '';
    img.style.setProperty('--i', idx);
    img.setAttribute('aria-hidden', 'true');
    el.appendChild(img);
  });
});

// Scroll Progress Hairline + Active Nav Highlight
(function initTopbarPolish() {
  const bar = document.getElementById('scroll-progress');
  const navAnchors = Array.from(document.querySelectorAll('.nav-links a[href^="#"]'));
  const sections = navAnchors
    .map((a) => ({ link: a, el: document.querySelector(a.getAttribute('href')) }))
    .filter((item) => item.el);

  function onScroll() {
    const doc = document.documentElement;
    const max = Math.max(1, doc.scrollHeight - doc.clientHeight);
    const pct = Math.min(100, Math.max(0, (window.scrollY / max) * 100));
    if (bar) bar.style.width = `${pct.toFixed(2)}%`;

    const trigger = window.scrollY + 180;
    let current = null;
    for (const item of sections) {
      if (item.el.offsetTop <= trigger) current = item;
    }
    navAnchors.forEach((a) => a.classList.toggle('active', current?.link === a));
  }

  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll, { passive: true });
  onScroll();
})();

// Scroll-Triggered Reveal Choreography & Interactive Card Spotlight
(function initRevealAndSpotlight() {
  const targets = document.querySelectorAll(
    '.teaser-frame, .section-head, .abstract-body, .video-wrap, .transfer-figure, .step-card, .bibtex-box'
  );
  targets.forEach((el, idx) => {
    el.classList.add('reveal');
    if (el.classList.contains('step-card')) {
      const siblingIndex = Array.from(el.parentElement.children).indexOf(el);
      el.style.setProperty('--delay', `${siblingIndex * 70}ms`);
    }
  });

  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('in-view');
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12, rootMargin: '0px 0px -40px 0px' }
    );
    targets.forEach((el) => io.observe(el));
  } else {
    targets.forEach((el) => el.classList.add('in-view'));
  }

  document.querySelectorAll('.step-card').forEach((card) => {
    card.addEventListener('mousemove', (e) => {
      const r = card.getBoundingClientRect();
      card.style.setProperty('--mx', `${e.clientX - r.left}px`);
      card.style.setProperty('--my', `${e.clientY - r.top}px`);
    });
  });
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
