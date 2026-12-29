// Fade out Django flash messages after a few seconds.
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".alert[data-autodismiss]").forEach((el) => {
    setTimeout(() => {
      const alert = bootstrap.Alert.getOrCreateInstance(el);
      alert.close();
    }, 5000);
  });
});

// Wishlist hearts: toggle without reloading the page.
document.addEventListener("submit", async (event) => {
  const form = event.target.closest(".wish-form");
  if (!form) return;
  event.preventDefault();
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    });
    const data = await response.json();
    if (data.login) {
      window.location.href = data.login;
      return;
    }
    if (form.closest(".wishlist-item")) {
      window.location.reload(); // wishlist page: refresh so the removed item disappears
      return;
    }
    form.querySelectorAll("i.bi").forEach((icon) => {
      icon.classList.toggle("bi-heart-fill", data.wishlisted);
      icon.classList.toggle("bi-heart", !data.wishlisted);
    });
    const label = form.querySelector(".label");
    if (label) label.textContent = data.wishlisted ? form.dataset.labelOn : form.dataset.labelOff;
    const badge = document.getElementById("wishlist-count");
    if (badge) {
      badge.textContent = data.count;
      badge.hidden = data.count === 0;
    }
  } catch (error) {
    form.submit(); // fall back to a normal form post
  }
});

// Newsletter signup: show the result under the form without leaving the page.
document.addEventListener("submit", async (event) => {
  const form = event.target.closest(".newsletter-form");
  if (!form) return;
  event.preventDefault();
  const status = form.querySelector(".newsletter-status");
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
    });
    const data = await response.json();
    status.textContent = data.message;
    if (data.ok) form.reset();
    button.disabled = false;
  } catch (error) {
    form.submit(); // fall back to a normal form post
  }
});
