// Shared Worker multi-session key signing; no Wallet application DOM or lifecycle.
    const WALLET_WORKER_ETHERS_ESM_URL = "https://cdn.jsdelivr.net/npm/ethers@6.13.4/+esm";
    let walletMskEthersModulePromise = null;
    const WALLET_DEV_CHAIN_ID_HEX = "0x28757b2";

    function walletNowIso() {
      return new Date().toISOString();
    }

    function walletValidAddress(value) {
      return /^0x[0-9a-fA-F]{40}$/.test(String(value || ""));
    }

    function walletNormalizeChainIdHex(value) {
      const text = String(value || "").trim().toLowerCase();
      if (!text) return "";
      try {
        if (/^0x[0-9a-f]+$/.test(text)) {
          return `0x${BigInt(text).toString(16)}`;
        }
        if (/^[0-9]+$/.test(text)) {
          return `0x${BigInt(text).toString(16)}`;
        }
      } catch {
        return text;
      }
      return text;
    }

    function walletShortAddress(value) {
      const text = String(value || "");
      return text.length > 18 ? `${text.slice(0, 10)}…${text.slice(-6)}` : text;
    }

    function walletGetEthers() {
      if (!window.ethers?.BrowserProvider) {
        throw new Error("ethers.js BrowserProvider is not loaded.");
      }
      return window.ethers;
    }

    function walletInjectedProvider() {
      const injected = window.ethereum;
      if (!injected) {
        throw new Error("Browser wallet provider not found.");
      }
      return injected;
    }

    function walletEthersReady() {
      return Boolean(window.ethers?.BrowserProvider);
    }

    function walletBrowserProvider() {
      const ethersLib = walletGetEthers();
      return new ethersLib.BrowserProvider(walletInjectedProvider());
    }

    async function walletMultisessionBrowserProvider() {
      // Preserve the proven standalone Wallet global loader if it is present.
      if (walletEthersReady()) return walletBrowserProvider();
      // The native Worker uses workerGetEthers() to import this same module for
      // Connect Wallet, but intentionally does not assign it to window.ethers.
      if (!walletMskEthersModulePromise) {
        walletMskEthersModulePromise = import(WALLET_WORKER_ETHERS_ESM_URL).catch((error) => {
          // A transient CDN failure must not permanently poison subsequent tries.
          walletMskEthersModulePromise = null;
          throw error;
        });
      }
      const ethersModule = await walletMskEthersModulePromise;
      if (!ethersModule || typeof ethersModule.BrowserProvider !== "function") {
        walletMskEthersModulePromise = null;
        throw new Error("MSK signer cannot load ethers BrowserProvider.");
      }
      return new ethersModule.BrowserProvider(walletInjectedProvider(), "any");
    }

    async function walletNetworkChainId(provider = walletBrowserProvider()) {
      const network = await provider.getNetwork();
      return walletNormalizeChainIdHex(network?.chainId);
    }

    function walletTextToHex(value) {
      const bytes = new TextEncoder().encode(String(value || ""));
      return `0x${Array.from(bytes).map((byte) => byte.toString(16).padStart(2, "0")).join("")}`;
    }

    function walletNewMultiSessionUserSlug() {
      // Stable Hub requires an independently generated, signed user_slug.
      // Use 256 bits of browser CSPRNG entropy; never fall back to Math.random.
      if (typeof window.crypto?.getRandomValues !== "function") {
        throw new Error("Secure browser randomness is required for multi-session key issuance.");
      }
      const bytes = new Uint8Array(32);
      window.crypto.getRandomValues(bytes);
      return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    }

    function walletBuildMultiSessionKeyMessage({walletAddress = "", chainId = "", origin = ""} = {}) {
      const now = walletNowIso();
      const expiresAt = new Date(Date.now() + 10 * 60 * 1000).toISOString();
      const requestEntropy = window.crypto && typeof window.crypto.randomUUID === "function"
        ? window.crypto.randomUUID()
        : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
      return {
        purpose: "request_multi_session_key",
        request_id: `msk_req_${requestEntropy}`,
        user_slug: walletNewMultiSessionUserSlug(),
        wallet_address: walletAddress,
        chain_id: walletNormalizeChainIdHex(chainId),
        origin: String(origin || window.location?.origin || "main-computer-worker"),
        issued_at: now,
        expires_at: expiresAt,
        version: "main-computer-multisession-key-request-v1"
      };
    }

    async function walletSignMultiSessionKeyMessage({requestContext = {}, origin = "", revocationKeyId = ""} = {}) {
      // Worker selects the Hub network.  Signing must NEVER switch it to the
      // standalone Wallet application's default Dev network.
      const requestedChainId = walletNormalizeChainIdHex(requestContext.chain_id || requestContext.chainId);
      if (!/^0x[1-9a-f][0-9a-f]*$/.test(requestedChainId)) {
        throw new Error("Multi-session key signing requires an explicit valid Worker chain_id.");
      }

      const provider = await walletMultisessionBrowserProvider();
      const signer = await provider.getSigner();
      const walletAddress = await signer.getAddress();
      const normalizedChainId = walletNormalizeChainIdHex(await walletNetworkChainId(provider));
      const expectedWallet = String(requestContext.wallet_address || requestContext.walletAddress || "").trim();

      if (!walletValidAddress(walletAddress)) {
        throw new Error("Browser wallet did not provide a valid 0x address.");
      }
      if (expectedWallet && expectedWallet.toLowerCase() !== walletAddress.toLowerCase()) {
        throw new Error(`Connected wallet ${walletShortAddress(walletAddress)} does not match Worker request ${walletShortAddress(expectedWallet)}.`);
      }
      if (normalizedChainId !== requestedChainId) {
        throw new Error(`Wallet is on ${normalizedChainId || "unknown chain"}; Worker requires ${requestedChainId}. Reconnect the selected Worker network before requesting a multi-session key.`);
      }

      const message = walletBuildMultiSessionKeyMessage({
        walletAddress,
        chainId: requestedChainId,
        origin
      });
      if (!revocationKeyId && Object.hasOwn(requestContext, "ring0_pass_id")) {
        const passId = requestContext.ring0_pass_id;
        if (typeof passId !== "string" || !/^r0p-[0-9a-f]{64}$/.test(passId)) {
          throw new Error("Invalid Ring 0 pass ID.");
        }
        message.ring0_pass_id = passId;
      }
      if (revocationKeyId) {
        // The Hub binds revocation to this exact key and recovered wallet.
        // The key identifier is never logged or persisted in browser storage.
        message.action = "revoke_multisession_key";
        message.key_id = revocationKeyId;
        message.cluster_id = String(requestContext.cluster_id || requestContext.clusterId || "");
        message.request_id = `revoke:${revocationKeyId}`;
      }
      const messageText = JSON.stringify(message);
      const signature = await signer.signMessage(messageText);

      // A chain/account change while the signature dialog is open invalidates
      // this request.  Never hand a stale network authorization to the Hub.
      const confirmedChainId = walletNormalizeChainIdHex(await walletNetworkChainId(provider));
      const confirmedWallet = await signer.getAddress();
      if (confirmedChainId !== requestedChainId || confirmedWallet.toLowerCase() !== walletAddress.toLowerCase()) {
        throw new Error("Wallet account or Worker network changed during multi-session key signing; reconnect and retry.");
      }

      return {
        kind: "main_computer_multisession_key_request",
        signing_method: "personal_sign",
        wallet_address: walletAddress,
        chain_id: normalizedChainId,
        message,
        message_text: messageText,
        message_hex: walletTextToHex(messageText),
        signature
      };
    }

    function requestMultiSessionKeySignature({requestContext = {}, origin = ""} = {}) {
      return walletSignMultiSessionKeyMessage({requestContext, origin});
    }

    function revokeMultiSessionKeySignature({requestContext = {}, origin = "", keyId = ""} = {}) {
      if (typeof keyId !== "string" || !/^msk[-_][A-Za-z0-9_-]{1,128}$/.test(keyId)) {
        throw new Error("Wallet-signed revocation requires an exact issued multi-session key ID.");
      }
      return walletSignMultiSessionKeyMessage({requestContext, origin, revocationKeyId: keyId});
    }

    window.MainComputerWalletLibrary = {
      ...(window.MainComputerWalletLibrary || {}),
      requestMultiSessionKeySignature,
      revokeMultiSessionKeySignature,
      buildMultiSessionKeyMessage: walletBuildMultiSessionKeyMessage,
      constants: {
        devChainIdHex: WALLET_DEV_CHAIN_ID_HEX,
        mskEthersLoader: "worker-esm-or-global-v1",
        purpose: "request_multi_session_key",
        kind: "main_computer_multisession_key_request"
      }
    };
