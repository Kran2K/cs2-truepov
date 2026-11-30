(() => {
  const copyBtn = document.getElementById("copy-cvar-btn");
  if (copyBtn) {
    const defaultLabel = copyBtn.textContent;
    let resetTimer = null;

    copyBtn.addEventListener("click", async () => {
      const cmd = copyBtn.getAttribute("data-copy") || "cl_drawhud_force_radar 0";
      try {
        await navigator.clipboard.writeText(cmd);
      } catch {
        const ta = document.createElement("textarea");
        ta.value = cmd;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      copyBtn.textContent = "Copied";
      if (resetTimer !== null) {
        clearTimeout(resetTimer);
      }
      resetTimer = setTimeout(() => {
        copyBtn.textContent = defaultLabel;
        resetTimer = null;
      }, 1500);
    });
  }

  const downloadBtn = document.getElementById("download-btn");
  const versionTag = document.getElementById("version-tag");
  if (downloadBtn && versionTag) {
    fetch("https://api.github.com/repos/Kran2K/cs2-truepov/releases/latest", {
      headers: { Accept: "application/vnd.github+json" },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((release) => {
        if (!release || typeof release !== "object") {
          return;
        }
        if (typeof release.tag_name === "string" && release.tag_name.trim()) {
          versionTag.textContent = ` (${release.tag_name.trim()})`;
        }
        if (Array.isArray(release.assets)) {
          const zipAsset = release.assets.find(
            (a) => a && typeof a.name === "string" && a.name.toLowerCase().endsWith(".zip") && a.browser_download_url
          );
          if (zipAsset) {
            downloadBtn.href = zipAsset.browser_download_url;
          }
        }
      })
      .catch(() => {
        // Keep static releases/latest fallback on network or rate-limit failure.
      });
  }
})();
