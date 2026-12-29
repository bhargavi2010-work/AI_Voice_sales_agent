/* =====================================================================
   VoxDemo AI — LiveKit Real-Time D-ID Echo Client (React-free!)
   - Lazy-loads pinned LiveKit browser SDK only when Echo is enabled
   - Connects to the D-ID Echo LiveKit room and attaches the remote video
     track directly to `#d-avatar-video`
   - Streams server-generated Edge TTS MP3 audio via `/api/avatar/echo/stream`
   - Sends instant barge-in interrupts via `/api/avatar/echo/interrupt`
   - Gracefully disconnects on product switch or page unload
   ===================================================================== */

(() => {
  const LIVEKIT_CDN = "https://cdn.jsdelivr.net/npm/livekit-client@2.9.2/dist/livekit-client.umd.min.js";

  class LiveKitEchoClient {
    constructor() {
      this.room = null;
      this.sessionId = null;
      this.connected = false;
      this.sdkPromise = null;
      this.videoEl = null;
      this.onDisconnect = null;
    }

    async loadSdk() {
      if (window.LivekitClient) return window.LivekitClient;
      if (this.sdkPromise) return this.sdkPromise;
      this.sdkPromise = new Promise((resolve, reject) => {
        const s = document.createElement("script");
        s.src = LIVEKIT_CDN;
        s.async = true;
        s.onload = () => (window.LivekitClient ? resolve(window.LivekitClient) : reject(new Error("LiveKit SDK missing")));
        s.onerror = () => reject(new Error("Failed to load LiveKit browser SDK"));
        document.head.appendChild(s);
      });
      return this.sdkPromise;
    }

    async connect(sessionId, productKey, videoEl, onDisconnect = null) {
      if (this.connected && this.sessionId === sessionId) return true;
      await this.close();

      this.sessionId = sessionId;
      this.videoEl = videoEl;
      this.onDisconnect = onDisconnect;

      try {
        const res = await fetch("/api/avatar/echo/session", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sessionId, product_key: productKey }),
        });
        if (!res.ok) return false;
        const creds = await res.json();
        if (!creds.ok || !creds.session_url || !creds.session_token) return false;

        const lk = await this.loadSdk();
        const wsUrl = String(creds.session_url).split("/room/")[0];
        const room = new lk.Room({ adaptiveStream: true, dynacast: true });

        room.on(lk.RoomEvent.TrackSubscribed, (track) => {
          if (track.kind === lk.Track.Kind.Video && this.videoEl) {
            track.attach(this.videoEl);
            this.videoEl.classList.remove("hidden");
            this.videoEl.classList.add("playing");
            this.videoEl.play().catch(() => {});
          } else if (track.kind === lk.Track.Kind.Audio) {
            const audioEl = track.attach();
            audioEl.dataset.echoAudio = "1";
            document.body.appendChild(audioEl);
          }
        });

        room.on(lk.RoomEvent.TrackUnsubscribed, (track) => {
          track.detach().forEach((el) => {
            if (el.dataset?.echoAudio) el.remove();
          });
        });

        room.on(lk.RoomEvent.Disconnected, () => {
          this.connected = false;
          this._cleanupVideo();
          if (typeof this.onDisconnect === "function") this.onDisconnect();
        });

        await room.connect(wsUrl, creds.session_token);
        this.room = room;
        this.connected = true;
        return true;
      } catch (err) {
        console.warn("[Echo] LiveKit connect failed, falling back:", err);
        await this.close();
        return false;
      }
    }

    async streamAudio(audioUrl, interruptFirst = false) {
      if (!this.connected || !this.sessionId || !audioUrl) return false;
      try {
        const res = await fetch("/api/avatar/echo/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            session_id: this.sessionId,
            audio_ref: audioUrl,
            interrupt_first: Boolean(interruptFirst),
          }),
        });
        return res.ok;
      } catch {
        return false;
      }
    }

    async interrupt() {
      if (!this.sessionId) return false;
      try {
        const res = await fetch("/api/avatar/echo/interrupt", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: this.sessionId }),
        });
        return res.ok;
      } catch {
        return false;
      }
    }

    _cleanupVideo() {
      document.querySelectorAll("audio[data-echo-audio='1']").forEach((el) => el.remove());
      if (this.videoEl) {
        this.videoEl.classList.remove("playing");
        this.videoEl.classList.add("hidden");
      }
    }

    async close() {
      const oldSession = this.sessionId;
      this.connected = false;
      this.sessionId = null;
      if (this.room) {
        try { await this.room.disconnect(); } catch {}
        this.room = null;
      }
      this._cleanupVideo();
      if (oldSession) {
        fetch("/api/avatar/echo/close", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: oldSession }),
          keepalive: true,
        }).catch(() => {});
      }
    }
  }

  window.VoxDemoEcho = new LiveKitEchoClient();
  window.addEventListener("beforeunload", () => {
    window.VoxDemoEcho?.close();
  });
})();
