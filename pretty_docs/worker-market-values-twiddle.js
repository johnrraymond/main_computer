// Paste in browser console on worker app, Worker view. Returns claim ledger.
await (async () => {
  const claims = [];
  const claim = (name, pass, evidence) => claims.push({name, pass: !!pass, evidence});
  const text = document.body.innerText;
  claim("market-values-label", /Ring 3 market values/.test(text), text.slice(0,200));
  claim("unavailable-not-assumed", /unavailable/.test(text) || /hub-kept/.test(text), "");
  claim("singular-pressed", document.querySelectorAll('[aria-pressed="true"]').length <= 1,
        document.querySelectorAll('[aria-pressed="true"]').length);
  console.table(claims); return claims;
})();
