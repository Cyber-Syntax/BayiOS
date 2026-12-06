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
    "campaign_type",
    "state",
    "date_from",
    "date_to",
  ];
  var IGNORED = ["page", "limit", "msg", "new"];

  function currentParams() {
    var params = new URLSearchParams(window.location.search);
    IGNORED.forEach(function (key) {
      params.delete(key);
    });
    // Empty values are kept here: an empty status/state is a real filter when
    // the page default is not empty (e.g. reservations default to "open").
    return params;
  }

  function exportParams(params) {
    var merged = new URLSearchParams(params);
    Array.from(merged.keys()).forEach(function (key) {
      // An empty status/state is a real filter: it means "all", overriding the
      // page's non-empty default (open/active). Keep it in export URLs.
      if (key === "status" || key === "state") return;
      if (!merged.get(key)) merged.delete(key);
    });
    return merged;
  }

  function defaultsOf(element, attribute) {
    try {
      return JSON.parse(element.getAttribute(attribute) || "{}");
    } catch (error) {
      return {};
    }
  }

  function filterActive(params, defaults) {
    return FILTER_KEYS.some(function (key) {
      var value = params.get(key);
      if (value === null) return false;
      return value !== (defaults[key] || "");
    });
  }

  function sync() {
    var params = currentParams();

    document.querySelectorAll("a[data-list-link]").forEach(function (link) {
      var base = link.getAttribute("data-list-link");
      if (!base) return;
      var merged = exportParams(params);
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
      element.hidden = !filterActive(
        params,
        defaultsOf(element, "data-list-clear")
      );
    });

    document.querySelectorAll("[data-list-filter-dot]").forEach(function (element) {
      element.hidden = !filterActive(
        params,
        defaultsOf(element, "data-list-filter-dot")
      );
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
