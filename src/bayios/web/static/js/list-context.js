(function () {
  "use strict";

  var FILTER_KEYS = [
    "q",
    "status",
    "category_id",
    "price_changed",
    "stock_status",
    "reservation",
    "date_filter",
    "date_start",
    "date_end",
  ];
  var IGNORED = ["page", "limit", "msg", "new"];

  function currentParams() {
    var params = new URLSearchParams(window.location.search);
    IGNORED.forEach(function (key) {
      params.delete(key);
    });
    Array.from(params.keys()).forEach(function (key) {
      if (!params.get(key)) params.delete(key);
    });
    return params;
  }

  function sync() {
    var params = currentParams();

    document.querySelectorAll("a[data-list-link]").forEach(function (link) {
      var base = link.getAttribute("data-list-link");
      if (!base) return;
      var merged = new URLSearchParams(params);
      var extra = link.getAttribute("data-list-params");
      if (extra) {
        new URLSearchParams(extra).forEach(function (value, key) {
          merged.set(key, value);
        });
      }
      var query = merged.toString();
      link.setAttribute("href", query ? base + "?" + query : base);
    });

    document.querySelectorAll("[data-list-clear]").forEach(function (element) {
      var defaults = {};
      try {
        defaults = JSON.parse(element.getAttribute("data-list-clear") || "{}");
      } catch (error) {
        defaults = {};
      }
      var active = FILTER_KEYS.some(function (key) {
        var value = params.get(key);
        if (value === null) return false;
        return value !== (defaults[key] || "");
      });
      element.hidden = !active;
    });

    var total = document.querySelector("[data-results-total]");
    var target = document.querySelector("[data-list-total]");
    if (total && target) {
      var suffix = total.getAttribute("data-count-suffix") || "";
      var count = total.getAttribute("data-results-total");
      target.textContent = (count + " " + suffix).trim();
    }
  }

  document.addEventListener("DOMContentLoaded", sync);
  document.addEventListener("htmx:afterSettle", sync);
  document.addEventListener("htmx:afterSwap", sync);
})();
