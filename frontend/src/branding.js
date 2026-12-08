export const DEFAULT_BRANDING = {
  character_name: 'J&J Chat BI',
  company_intro: 'Intelligent AskBI',
  theme_id: 'jj',
  logo_kind: 'preset',
  logo_preset_id: 'jj-medtech',
  logo_url: '/brand/jj-medtech-logo.png',
  tokens: {
    accent: '#eb1700',
    'accent-dark': '#b31200',
    'accent-soft': '#fdeae6',
    'accent-rgb': '235, 23, 0',
    'accent-glow-rgb': '235, 23, 0',
    plum: '#242630',
    'plum-rgb': '36, 38, 48',
    navy: '#203662',
    cyan: '#3fb9c2',
    gold: '#c48a24',
    success: '#227257',
    danger: '#a63838',
    warning: '#986716',
    bg: '#f5f5f7',
    paper: '#ffffff',
    surface: '#ffffff',
    ink: '#242630',
    'ink-2': '#686a75',
    'ink-3': '#888a95',
    line: 'rgba(36, 38, 48, .08)',
    'line-strong': 'rgba(36, 38, 48, .14)',
    shadow: '0 10px 30px rgba(36, 38, 48, .06)',
    'shadow-lg': '0 22px 56px rgba(36, 38, 48, .12)',
    'composer-bg': '#ffffff',
  },
  themes: [],
  logos: [],
  updated_at: null,
}

export function applyBrandingToDocument(branding = DEFAULT_BRANDING) {
  const tokens = branding.tokens || DEFAULT_BRANDING.tokens
  const root = document.documentElement
  Object.entries(tokens).forEach(([key, value]) => {
    if (typeof value === 'string' && value) root.style.setProperty(`--${key}`, value)
  })
  if (branding.theme_id) root.dataset.theme = branding.theme_id
  const name = branding.character_name || DEFAULT_BRANDING.character_name
  const intro = branding.company_intro || DEFAULT_BRANDING.company_intro
  document.title = `${name} · ${intro}`
  const icon = document.querySelector('link[rel="icon"]')
  if (icon && branding.logo_url) {
    icon.href = branding.logo_url === DEFAULT_BRANDING.logo_url
      ? new URL('./assets/jj-favicon.ico', import.meta.url).href
      : branding.logo_url
  }
}

export function mergeBranding(payload) {
  return {
    ...DEFAULT_BRANDING,
    ...payload,
    tokens: { ...DEFAULT_BRANDING.tokens, ...(payload?.tokens || {}) },
    themes: payload?.themes || DEFAULT_BRANDING.themes,
    logos: payload?.logos || DEFAULT_BRANDING.logos,
  }
}
