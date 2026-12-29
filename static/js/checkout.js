// Checkout: show/hide the new-address and card sections, and keep the total in step with the shipping choice.
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("checkout-form");
  if (!form) return;
  const newAddress = document.getElementById("new-address");
  const cardFields = document.getElementById("card-fields");
  const shipEl = document.getElementById("ship-cost");
  const totalEl = document.getElementById("grand-total");
  const base = parseFloat(totalEl.dataset.base);
  const money = (n) => totalEl.dataset.currency + n.toFixed(2);
  const hasSavedAddresses = !!form.querySelector('input[type="radio"][name="address"]');

  function sync() {
    if (hasSavedAddresses) {
      const address = form.querySelector('input[name="address"]:checked');
      newAddress.hidden = !(address && address.value === "new");
    }
    const payment = form.querySelector('input[name="payment"]:checked');
    cardFields.hidden = !(payment && payment.value === "card");

    const shipping = form.querySelector('input[name="shipping"]:checked');
    const cost = shipping ? parseFloat(shipping.dataset.cost) : 0;
    shipEl.textContent = cost === 0 ? "Free" : money(cost);
    totalEl.textContent = money(base + cost);
  }

  form.addEventListener("change", sync);
  sync();
});
