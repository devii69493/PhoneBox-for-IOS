export const PHONE_COLS = 12;
export const PHONE_ROWS = 6;
export const PHONE_ASPECT = 752 / 333;
export const TABLET_MIN_PX = 600;
export const MAX_ROWS = 18;
const PAD_X = 28;
const PAD_Y = 27;
export function gridForViewport(width, height, { tabletRows = false } = {}) {
  const w = Math.max(1, Number(width) || 1);
  const h = Math.max(1, Number(height) || 1);
  const portrait = h > w * 1.05;
  const tablet = tabletRows && Math.min(w, h) >= TABLET_MIN_PX;
  if (portrait) return { cols: tablet ? PHONE_COLS : 6, rows: PHONE_ROWS, tablet, portrait: true };
  if (!tablet) return { cols: PHONE_COLS, rows: PHONE_ROWS, tablet: false, portrait: false };
  const aspect = Math.max(1, w - PAD_X) / Math.max(1, h - PAD_Y);
  if (aspect >= PHONE_ASPECT * 0.92) return { cols: PHONE_COLS, rows: PHONE_ROWS, tablet: false, portrait: false };
  const rows = Math.max(PHONE_ROWS, Math.min(MAX_ROWS, Math.round(PHONE_ROWS * PHONE_ASPECT / aspect)));
  return { cols: PHONE_COLS, rows, tablet: rows > PHONE_ROWS, portrait: false };
}
export function designGrid(width, height, options) {
  const w = Math.max(1, Number(width) || 1);
  const h = Math.max(1, Number(height) || 1);
  return gridForViewport(Math.max(w, h), Math.min(w, h), options);
}
export function placeWidget(w, cols, rows) {
  const x = w?.x ?? 0, y = w?.y ?? 0, ww = w?.w ?? 1, hh = w?.h ?? 1;
  if (x >= cols || y >= rows) return null;
  return { x, y, w: Math.min(ww, cols - x), h: Math.min(hh, rows - y) };
}
export function widgetsOnGrid(widgets, cols, rows) {
  return (widgets || []).filter((w) => placeWidget(w, cols, rows));
}
