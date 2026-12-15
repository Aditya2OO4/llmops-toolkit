/** A full page load (after sign-in or sign-out): every screen starts fresh. Tests replace it. */
export function openPage(path: string): void {
  window.location.assign(path);
}
