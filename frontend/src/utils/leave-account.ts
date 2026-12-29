/** A full load drops everything the screens still hold of the account that was signed in. */
export function leaveAccount(href: string) {
  // The browser's Back button can bring back a page it kept in memory, still showing the data.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) window.location.reload();
  });
  window.location.assign(href);
}
