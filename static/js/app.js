/* GLOBAL STORE — front-end behaviour (progressive enhancement, no deps). */
(function () {
  "use strict";

  const GS = (window.GS = window.GS || {});
  const csrf = GS.csrf || "";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  /* ------------------------------------------------------------------ */
  /* Toast                                                              */
  /* ------------------------------------------------------------------ */
  let toastTimer = null;
  function toast(message, kind) {
    const wrap = document.getElementById("toastWrap");
    if (!wrap) return;
    wrap.textContent = message;
    wrap.classList.toggle("err", kind === "error");
    wrap.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => wrap.classList.remove("show"), 3200);
  }
  GS.toast = toast;
  window.gsToast = toast;

  /* ------------------------------------------------------------------ */
  /* Fetch helpers                                                      */
  /* ------------------------------------------------------------------ */
  async function postForm(url, data) {
    const body = new FormData();
    Object.entries(data || {}).forEach(([k, v]) => body.append(k, v));
    if (csrf) body.append("csrf_token", csrf);
    const res = await fetch(url, {
      method: "POST",
      body,
      headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
      credentials: "same-origin",
    });
    let payload = {};
    try {
      payload = await res.json();
    } catch (_) {
      payload = {};
    }
    if (res.status === 401 && payload.login_url) {
      window.location.href = payload.login_url;
      throw new Error("login_required");
    }
    if (!res.ok || payload.ok === false) {
      throw new Error(payload.message || "Something went wrong. Please try again.");
    }
    return payload;
  }

  function setCartBadge(n) {
    document.querySelectorAll(".cart-badge").forEach((el) => {
      if (n > 0) {
        el.textContent = n;
        el.hidden = false;
      } else {
        el.remove();
      }
    });
    if (n > 0 && !document.querySelector(".cart-badge")) {
      const btn = document.querySelector(".cart-btn");
      if (btn) {
        const badge = document.createElement("span");
        badge.className = "cart-badge";
        badge.textContent = n;
        btn.appendChild(badge);
      }
    }
  }

  /* ------------------------------------------------------------------ */
  /* Navigation                                                         */
  /* ------------------------------------------------------------------ */
  const nav = document.getElementById("nav");
  const onScroll = () => {
    if (nav) nav.classList.toggle("scrolled", window.scrollY > 12);
  };
  onScroll();
  window.addEventListener("scroll", onScroll, { passive: true });

  const mobileMenu = document.getElementById("mobileMenu");
  const openMenu = () => {
    if (!mobileMenu) return;
    mobileMenu.hidden = false;
    document.body.classList.add("menu-open");
  };
  const closeMenu = () => {
    if (!mobileMenu) return;
    mobileMenu.hidden = true;
    document.body.classList.remove("menu-open");
  };
  document.getElementById("menuBtn")?.addEventListener("click", openMenu);
  document.getElementById("menuClose")?.addEventListener("click", closeMenu);
  mobileMenu?.querySelectorAll("a").forEach((a) => a.addEventListener("click", closeMenu));

  const adminSide = document.querySelector(".admin-side");
  document.getElementById("adminMenuBtn")?.addEventListener("click", () => {
    adminSide?.classList.toggle("open");
  });
  document.addEventListener("click", (e) => {
    if (adminSide?.classList.contains("open") && !adminSide.contains(e.target)
        && e.target.id !== "adminMenuBtn") {
      adminSide.classList.remove("open");
    }
  });

  document.querySelectorAll(".nav-drop-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      if (!finePointer) return;
      e.preventDefault();
      btn.parentElement.classList.toggle("open");
    });
  });

  /* ------------------------------------------------------------------ */
  /* Reveal on scroll                                                   */
  /* ------------------------------------------------------------------ */
  const revealEls = document.querySelectorAll(".reveal");
  if (!reduceMotion && "IntersectionObserver" in window) {
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("in");
            io.unobserve(entry.target);
          }
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.08 }
    );
    revealEls.forEach((el) => io.observe(el));
  } else {
    revealEls.forEach((el) => el.classList.add("in"));
  }

  /* ------------------------------------------------------------------ */
  /* Hero rotator                                                       */
  /* ------------------------------------------------------------------ */
  const rotator = document.getElementById("rotator");
  if (rotator && !reduceMotion) {
    const words = ["everything", "electronics", "fashion", "beauty", "home", "groceries"];
    let i = 0;
    setInterval(() => {
      i = (i + 1) % words.length;
      rotator.style.opacity = "0";
      setTimeout(() => {
        rotator.textContent = words[i];
        rotator.style.opacity = "1";
      }, 220);
    }, 2600);
  }

  /* ------------------------------------------------------------------ */
  /* 3D tilt cards                                                      */
  /* ------------------------------------------------------------------ */
  if (finePointer && !reduceMotion) {
    document.querySelectorAll("[data-tilt='1']").forEach((card) => {
      let raf = null;
      const move = (e) => {
        const rect = card.getBoundingClientRect();
        const px = (e.clientX - rect.left) / rect.width - 0.5;
        const py = (e.clientY - rect.top) / rect.height - 0.5;
        cancelAnimationFrame(raf);
        raf = requestAnimationFrame(() => {
          card.style.transform = `perspective(900px) rotateX(${(-py * 6).toFixed(2)}deg) rotateY(${(px * 8).toFixed(2)}deg) translateY(-4px)`;
          card.style.setProperty("--shine-x", `${((px + 0.5) * 100).toFixed(1)}%`);
          card.style.setProperty("--shine-y", `${((py + 0.5) * 100).toFixed(1)}%`);
        });
      };
      card.addEventListener("pointermove", move);
      card.addEventListener("pointerleave", () => {
        cancelAnimationFrame(raf);
        card.style.transform = "";
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Quantity steppers                                                  */
  /* ------------------------------------------------------------------ */
  document.querySelectorAll("[data-qty]").forEach((wrap) => {
    const input = wrap.querySelector("input[type='number']");
    if (!input) return;
    wrap.querySelectorAll("[data-step]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const step = Number(btn.dataset.step) || 0;
        const min = Number(input.min || 1);
        const max = Number(input.max || 9999);
        const next = Math.max(min, Math.min(max, (Number(input.value) || min) + step));
        input.value = next;
        input.dispatchEvent(new Event("change", { bubbles: true }));
      });
    });
  });

  /* ------------------------------------------------------------------ */
  /* Product gallery                                                    */
  /* ------------------------------------------------------------------ */
  const mainImg = document.getElementById("mainImg");
  document.querySelectorAll(".pdp-thumbs .thumb").forEach((thumb) => {
    thumb.addEventListener("click", () => {
      if (!mainImg) return;
      mainImg.src = thumb.dataset.src;
      if (thumb.dataset.srcset) mainImg.srcset = thumb.dataset.srcset;
      else mainImg.removeAttribute("srcset");
      document.querySelectorAll(".pdp-thumbs .thumb").forEach((t) => t.classList.remove("active"));
      thumb.classList.add("active");
    });
  });

  /* ------------------------------------------------------------------ */
  /* Variant selector — price + stock                                   */
  /* ------------------------------------------------------------------ */
  const variantSel = document.getElementById("variantSel");
  const priceEl = document.getElementById("pdpPrice");
  const oldPriceEl = document.getElementById("pdpOld");
  if (variantSel) {
    const qtyInput = document.querySelector("[data-qty] input[name='qty']");
    const currency = (priceEl?.textContent || "").trim().replace(/[\d,.\s]/g, "");
    const symbol = currency || "$";
    const fmt = (cents) => {
      const n = (cents / 100).toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
      return symbol + n;
    };
    const update = () => {
      const opt = variantSel.options[variantSel.selectedIndex];
      if (!opt) return;
      if (opt.dataset.price && priceEl) priceEl.textContent = fmt(Number(opt.dataset.price));
      if (oldPriceEl && opt.dataset.originalPrice)
        oldPriceEl.textContent = fmt(Number(opt.dataset.originalPrice));
      const stock = Number(opt.dataset.stock || 0);
      if (qtyInput) {
        qtyInput.max = Math.max(stock, 1);
        if (Number(qtyInput.value) > stock) qtyInput.value = Math.max(stock, 1);
      }
    };
    variantSel.addEventListener("change", update);
    update();
  }

  /* ------------------------------------------------------------------ */
  /* Add to cart / buy now                                              */
  /* ------------------------------------------------------------------ */
  const addForm = document.getElementById("addForm");
  if (addForm) {
    const submitBtn = addForm.querySelector("button[type='submit']");
    const buyBtn = addForm.querySelector(".buy-now");

    const add = async () => {
      const data = {
        product_id: addForm.querySelector("input[name='product_id']").value,
        qty: addForm.querySelector("input[name='qty']")?.value || 1,
      };
      if (variantSel) data.variant_id = variantSel.value;
      return postForm(addForm.action, data);
    };

    addForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (submitBtn) submitBtn.disabled = true;
      try {
        const payload = await add();
        setCartBadge(payload.cart_count || 0);
        toast("Added to cart", "success");
      } catch (err) {
        if (err.message !== "login_required") toast(err.message, "error");
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });

    buyBtn?.addEventListener("click", async () => {
      buyBtn.disabled = true;
      try {
        const payload = await add();
        setCartBadge(payload.cart_count || 0);
        window.location.href = "/checkout";
      } catch (err) {
        if (err.message !== "login_required") toast(err.message, "error");
        buyBtn.disabled = false;
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Wishlist toggle                                                    */
  /* ------------------------------------------------------------------ */
  document.querySelectorAll("[data-wish]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const payload = await postForm("/wishlist/toggle", {
          product_id: btn.dataset.wish,
        });
        btn.classList.toggle("active", payload.in_wishlist);
        toast(payload.in_wishlist ? "Saved to wishlist" : "Removed from wishlist", "success");
      } catch (err) {
        if (err.message !== "login_required") toast(err.message, "error");
      }
    });
  });

  /* ------------------------------------------------------------------ */
  /* Cart page — smooth update/remove                                   */
  /* ------------------------------------------------------------------ */
  document.querySelectorAll(".ci-qty-form").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await postForm(form.action, {
          item_id: form.querySelector("input[name='item_id']").value,
          qty: form.querySelector("input[name='qty']").value,
        });
        window.location.reload();
      } catch (err) {
        if (err.message !== "login_required") toast(err.message, "error");
      }
    });
  });

  document.querySelectorAll("form[action$='/cart/remove']").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await postForm(form.action, {
          item_id: form.querySelector("input[name='item_id']").value,
        });
        window.location.reload();
      } catch (err) {
        if (err.message !== "login_required") toast(err.message, "error");
      }
    });
  });

  /* ------------------------------------------------------------------ */
  /* Checkout                                                           */
  /* ------------------------------------------------------------------ */
  document.querySelectorAll(".saved-addr").forEach((btn) => {
    btn.addEventListener("click", () => {
      const map = {
        full_name: btn.dataset.name,
        line1: btn.dataset.line1,
        line2: btn.dataset.line2,
        city: btn.dataset.city,
        state: btn.dataset.state,
        postal: btn.dataset.postal,
        phone: btn.dataset.phone,
        country: btn.dataset.country,
      };
      Object.entries(map).forEach(([name, value]) => {
        const field = document.querySelector(`#checkoutForm [name='${name}']`);
        if (field && value !== undefined) field.value = value;
      });
      document.querySelectorAll(".saved-addr").forEach((b) => b.classList.remove("sel"));
      btn.classList.add("sel");
      toast("Address filled in", "success");
    });
  });

  document.querySelectorAll(".pay-opt input[type='radio']").forEach((radio) => {
    radio.addEventListener("change", () => {
      document.querySelectorAll(".pay-opt").forEach((o) => o.classList.remove("sel"));
      radio.closest(".pay-opt")?.classList.add("sel");
    });
  });

  const countrySel = document.getElementById("countrySel");
  if (countrySel) {
    countrySel.addEventListener("change", () => {
      const url = new URL(window.location.href);
      url.searchParams.set("country", countrySel.value);
      window.location.href = url.toString();
    });
  }

  /* ------------------------------------------------------------------ */
  /* Mobile filters                                                     */
  /* ------------------------------------------------------------------ */
  document.getElementById("filterToggle")?.addEventListener("click", () => {
    document.getElementById("filters")?.classList.toggle("open");
  });

  /* ------------------------------------------------------------------ */
  /* Card payment form                                                  */
  /* ------------------------------------------------------------------ */
  const testCard = document.getElementById("card_number");
  if (testCard) {
    testCard.addEventListener("input", () => {
      const digits = testCard.value.replace(/\D/g, "").slice(0, 19);
      testCard.value = digits.replace(/(.{4})/g, "$1 ").trim();
    });
  }
  const testExpiry = document.getElementById("card_expiry");
  if (testExpiry) {
    testExpiry.addEventListener("input", () => {
      const digits = testExpiry.value.replace(/\D/g, "").slice(0, 4);
      testExpiry.value = digits.length > 2 ? `${digits.slice(0, 2)}/${digits.slice(2)}` : digits;
    });
  }
  const testCvv = document.getElementById("card_cvv");
  if (testCvv) {
    testCvv.addEventListener("input", () => {
      testCvv.value = testCvv.value.replace(/\D/g, "").slice(0, 4);
    });
  }
  document.querySelectorAll("[data-payment-form]").forEach((form) => {
    form.addEventListener("submit", () => {
      if (!form.checkValidity()) return;
      const card = form.closest(".testpay-card");
      const overlay = card?.querySelector("[data-processing]");
      const button = form.querySelector("button[type='submit']");
      if (overlay) overlay.hidden = false;
      if (button) {
        button.disabled = true;
        if (button.dataset.submitLabel) {
          button.textContent = button.dataset.submitLabel;
        }
      }
    });
  });
  document.getElementById("testpayError")?.focus();

  /* ------------------------------------------------------------------ */
  /* Receipt printing                                                   */
  /* ------------------------------------------------------------------ */
  document.querySelector("[data-print-receipt]")?.addEventListener("click", () => {
    window.print();
  });

  /* ------------------------------------------------------------------ */
  /* Flash messages fade                                                */
  /* ------------------------------------------------------------------ */
  document.querySelectorAll(".flash").forEach((el) => {
    setTimeout(() => el.classList.add("flash-out"), 6000);
  });

  /* ------------------------------------------------------------------ */
  /* Image fallback                                                     */
  /* ------------------------------------------------------------------ */
  document.querySelectorAll("img").forEach((img) => {
    img.addEventListener("error", function () {
      // Inline onerror handlers (templates) handle the first failure and
      // clear srcset; this catches any remaining broken image.
      if (this.dataset.fallback || this.src.endsWith("/static/img/placeholder.svg")) return;
      this.dataset.fallback = "1";
      this.removeAttribute("srcset");
      this.src = "/static/img/placeholder.svg";
    });
  });
})();
