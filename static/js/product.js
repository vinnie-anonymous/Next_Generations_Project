// Product detail: gallery thumbnails, size/colour availability, quantity.
document.addEventListener("DOMContentLoaded", () => {
  // Gallery
  const mainImage = document.getElementById("main-image");
  document.querySelectorAll(".thumb-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      mainImage.src = btn.dataset.src;
      document.querySelectorAll(".thumb-btn").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  // Variants
  const form = document.getElementById("buy-form");
  const dataEl = document.getElementById("variants-data");
  if (!form || !dataEl) return;

  const variants = JSON.parse(dataEl.textContent);
  const hasSize = form.dataset.hasSize === "1";
  const hasColor = form.dataset.hasColor === "1";
  const sizeInputs = [...form.querySelectorAll('input[name="size"]')];
  const colorInputs = [...form.querySelectorAll('input[name="color"]')];
  const variantInput = form.querySelector('input[name="variant_id"]');
  const qty = form.querySelector('input[name="quantity"]');
  const stockMsg = document.getElementById("stock-msg");
  const addBtn = document.getElementById("add-btn");

  const chosen = (inputs) => (inputs.find((i) => i.checked) || {}).value || null;

  function updateAvailability() {
    let size = chosen(sizeInputs);
    let color = chosen(colorInputs);
    sizeInputs.forEach((i) => {
      const ok = variants.some((v) => v.size === i.value && v.stock > 0 && (!color || v.color === color));
      i.disabled = !ok;
      if (!ok && i.checked) i.checked = false;
    });
    size = chosen(sizeInputs);
    colorInputs.forEach((i) => {
      const ok = variants.some((v) => v.color === i.value && v.stock > 0 && (!size || v.size === size));
      i.disabled = !ok;
      if (!ok && i.checked) i.checked = false;
    });
    return [chosen(sizeInputs), chosen(colorInputs)];
  }

  function refresh() {
    const [size, color] = updateAvailability();
    const ready = (!hasSize || size) && (!hasColor || color);
    const match = ready ? variants.find((v) => (!hasSize || v.size === size) && (!hasColor || v.color === color)) : null;
    variantInput.value = match ? match.id : "";

    if (!ready) {
      stockMsg.textContent = hasSize && !size ? "Select a size" : "Select a colour";
      addBtn.disabled = true;
    } else if (!match || match.stock < 1) {
      stockMsg.textContent = "Out of stock";
      addBtn.disabled = true;
    } else {
      stockMsg.textContent = match.stock <= 5 ? `Only ${match.stock} left` : "In stock";
      addBtn.disabled = false;
      qty.max = Math.min(match.stock, 10);
      if (Number(qty.value) > Number(qty.max)) qty.value = qty.max;
    }
  }

  form.querySelectorAll('input[name="size"], input[name="color"]').forEach((i) => i.addEventListener("change", refresh));
  form.querySelectorAll(".qty button").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = Number(qty.value || 1) + Number(btn.dataset.step);
      qty.value = Math.max(Number(qty.min), Math.min(Number(qty.max), next));
    });
  });
  refresh();
});
