(function () {
  const COMMON_HOST_PARTS = new Set([
    "apply",
    "career",
    "careers",
    "campus",
    "hr",
    "job",
    "jobs",
    "join",
    "recruit",
    "zhaopin"
  ]);

  function detectCompany(url, catalog, customCompanies = {}) {
    const parsed = typeof url === "string" ? new URL(url) : url;
    const host = parsed.hostname.toLowerCase();
    const custom = detectCustomCompany(host, customCompanies);
    if (custom) {
      return custom;
    }

    for (const company of catalog?.companies || []) {
      if ((company.domains || []).some(domain => domainMatches(host, domain))) {
        return companyInfo(company, providerByKey(catalog, company.provider));
      }
    }

    const provider = detectProvider(parsed, catalog);
    if (provider) {
      return {
        company: "",
        label: provider.label,
        provider: provider.key,
        mode: provider.progress?.mode || "manual_query",
        source: "provider"
      };
    }

    return null;
  }

  function detectProvider(url, catalog) {
    const parsed = typeof url === "string" ? new URL(url) : url;
    const host = parsed.hostname.toLowerCase();
    return (catalog?.providers || []).find(provider => (provider.domains || []).some(domain => domainMatches(host, domain))) || null;
  }

  function detectCustomCompany(host, customCompanies) {
    const normalizedHost = host.toLowerCase();
    for (const [domain, company] of Object.entries(customCompanies || {})) {
      const normalizedDomain = domain.toLowerCase();
      if (normalizedHost === normalizedDomain || normalizedHost.endsWith(`.${normalizedDomain}`)) {
        return {
          company: company.company,
          label: company.label,
          provider: company.provider || null,
          mode: company.mode || "manual_query",
          source: "local"
        };
      }
    }
    return null;
  }

  function companyInfo(company, provider) {
    return {
      company: company.key,
      label: company.label,
      provider: company.provider === "custom" ? null : company.provider || provider?.key || null,
      mode: company.progress?.mode || provider?.progress?.mode || "auto",
      source: "catalog"
    };
  }

  function providerByKey(catalog, key) {
    if (!key || key === "custom") {
      return null;
    }
    return (catalog?.providers || []).find(provider => provider.key === key) || null;
  }

  function companyFromManualLabel(label, url, catalog) {
    const parsed = typeof url === "string" ? new URL(url) : url;
    const provider = detectProvider(parsed, catalog);
    return {
      company: companyKeyFromHost(parsed.hostname),
      label: label.trim(),
      provider: provider?.key || null,
      mode: provider?.progress?.mode || "manual_query",
      source: "manual"
    };
  }

  function companyKeyFromHost(host) {
    const parts = host.toLowerCase().split(".").filter(Boolean);
    for (const part of parts) {
      const cleaned = part.replace(/[^a-z0-9_-]+/g, "");
      if (cleaned && cleaned.length > 1 && !COMMON_HOST_PARTS.has(cleaned)) {
        return cleaned;
      }
    }
    return "company";
  }

  function domainMatches(host, pattern) {
    const normalized = String(pattern || "").toLowerCase();
    if (normalized.startsWith("*.")) {
      const suffix = normalized.slice(2);
      return host === suffix || host.endsWith(`.${suffix}`);
    }
    return host === normalized || host.endsWith(`.${normalized}`);
  }

  globalThis.JobApplicationTrackerCompanyDetection = {
    companyFromManualLabel,
    detectCompany,
    detectProvider,
    domainMatches
  };
})();
