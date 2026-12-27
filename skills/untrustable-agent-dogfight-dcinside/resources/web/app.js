(() => {
  const el = (id) => document.getElementById(id);

  let currentState = null;
  const BOARD_POSTS_PAGE_SIZE = 5;
  const VALID_POST_SORTS = new Set(["newest", "active", "hot", "oldest"]);
  const savedPostSort = localStorage.getItem("dc_gallery_post_sort") || "newest";
  let boardPostsSort = VALID_POST_SORTS.has(savedPostSort) ? savedPostSort : "newest";
  let selectedPostId = null;
  let boardPostsPage = 1;
  let replyTargetId = null;
  let activeFilter = "all";
  let nickFilter = "";
  let searchQuery = "";
  let toastTimer = null;
  let nickInitialized = false;
  let isFirstRender = true;
  let unseenCount = 0;
  let dialSyncBusy = false;
  const knownCommentIds = new Set();
  const commentNodes = new Map();
  let serverShutDown = false;
  let eventSource = null;

  // Theme preference
  const savedTheme = localStorage.getItem("dc_gallery_theme") || "light";
  if (savedTheme === "dark") {
    document.body.classList.add("theme-dark");
    el("btn-theme").textContent = "라이트";
  }

  el("btn-theme").addEventListener("click", () => {
    const isDark = document.body.classList.toggle("theme-dark");
    el("btn-theme").textContent = isDark ? "라이트" : "다크";
    localStorage.setItem("dc_gallery_theme", isDark ? "dark" : "light");
  });

  function showToast(msg, isError = false) {
    const t = el("toast");
    t.textContent = msg;
    t.classList.toggle("error", isError);
    t.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.add("hidden"), 3000);
  }

  function openModal({ title, desc, showInput = false, placeholder = "", confirmText = "확인" }) {
    return new Promise((resolve) => {
      const backdrop = el("modal-backdrop");
      const input = el("modal-input");
      el("modal-title").textContent = title;
      el("modal-desc").textContent = desc;
      el("modal-confirm").textContent = confirmText;
      input.classList.toggle("hidden", !showInput);
      input.value = "";
      input.placeholder = placeholder;
      backdrop.classList.remove("hidden");
      if (showInput) setTimeout(() => input.focus(), 20);

      const cleanup = (val) => {
        backdrop.classList.add("hidden");
        el("modal-confirm").onclick = null;
        el("modal-cancel").onclick = null;
        backdrop.onclick = null;
        input.onkeydown = null;
        resolve(val);
      };

      el("modal-confirm").onclick = () => cleanup(showInput ? input.value : true);
      el("modal-cancel").onclick = () => cleanup(null);
      backdrop.onclick = (e) => { if (e.target === backdrop) cleanup(null); };
      input.onkeydown = (e) => {
        if (e.key === "Enter") { e.preventDefault(); cleanup(input.value); }
        if (e.key === "Escape") cleanup(null);
      };
    });
  }

  function shortTime(ts) {
    if (!ts) return "";
    const parts = String(ts).split(" ");
    return parts.length > 1 ? parts[1] : ts;
  }

  function isNearBottom() {
    return window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 180;
  }

  function updateJumpButton() {
    const btn = el("jump-new-btn");
    if (unseenCount > 0 && !isNearBottom()) {
      btn.textContent = `새 댓글 ${unseenCount}개 ↓`;
      btn.classList.remove("hidden");
    } else {
      unseenCount = 0;
      btn.classList.add("hidden");
    }
  }

  window.addEventListener("scroll", () => {
    if (isNearBottom()) {
      unseenCount = 0;
      el("jump-new-btn").classList.add("hidden");
    }
  });

  el("jump-new-btn").addEventListener("click", () => {
    el("user-comment-form").scrollIntoView({ behavior: "smooth", block: "end" });
    unseenCount = 0;
    el("jump-new-btn").classList.add("hidden");
  });

  function setReplyTarget(commentId, nick) {
    replyTargetId = commentId;
    if (commentId) {
      el("reply-target-text").textContent = `#${commentId} ${nick} 답글`;
      el("reply-indicator").classList.remove("hidden");
      el("user-comment-body").focus();
    } else {
      el("reply-indicator").classList.add("hidden");
    }
  }

  function setNickFilter(nick) {
    nickFilter = nick || "";
    const pill = el("nick-filter-pill");
    if (nickFilter) {
      el("nick-filter-label").textContent = nickFilter;
      pill.classList.remove("hidden");
    } else {
      pill.classList.add("hidden");
    }
    applyFilters();
  }

  el("btn-clear-nick").addEventListener("click", () => setNickFilter(""));

  function userNick() {
    const fallback = (currentState && currentState.viewer && currentState.viewer.default_nick) || "";
    return (el("user-nick").value || fallback).trim() || fallback;
  }

  function currentPostId() {
    if (selectedPostId) return selectedPostId;
    if (currentState && currentState.post_id) return currentState.post_id;
    return null;
  }

  function switchPost(postId) {
    const pid = Number(postId);
    if (!pid || pid === selectedPostId) return;
    selectedPostId = pid;
    replyTargetId = null;
    el("reply-indicator").classList.add("hidden");
    knownCommentIds.clear();
    commentNodes.clear();
    el("comments-list").innerHTML = '<div id="comments-empty" class="empty-state">댓글을 불러오는 중입니다...</div>';
    isFirstRender = true;
    unseenCount = 0;
    el("jump-new-btn").classList.add("hidden");
    if (eventSource) {
      try { eventSource.close(); } catch (_) {}
      eventSource = null;
    }
    refreshFallback();
    startStream();
  }

  function sortBoardPosts(posts) {
    const arr = posts.slice();
    if (boardPostsSort === "oldest") {
      arr.sort((a, b) => (a.post_no || 0) - (b.post_no || 0));
    } else if (boardPostsSort === "hot") {
      arr.sort((a, b) => ((b.heat_score || 0) - (a.heat_score || 0)) || ((b.post_no || 0) - (a.post_no || 0)));
    } else if (boardPostsSort === "active") {
      arr.sort((a, b) => {
        const ta = String(a.last_comment_at || a.created_at || "");
        const tb = String(b.last_comment_at || b.created_at || "");
        return tb.localeCompare(ta) || ((b.post_no || 0) - (a.post_no || 0));
      });
    } else {
      arr.sort((a, b) => (b.post_no || 0) - (a.post_no || 0));
    }
    return arr;
  }

  function renderBoardPosts(state) {
    const card = el("board-posts-card");
    const list = el("board-posts-list");
    const newBtn = el("btn-new-post");
    if (!card || !list) return;
    const posts = state.posts || [];
    const allowMulti = Boolean(state.settings && state.settings.allow_multi_post);
    const showCard = allowMulti || posts.length > 1;
    card.classList.toggle("hidden", !showCard);
    if (!showCard) return;

    const sortSel = el("board-posts-sort");
    if (sortSel && sortSel.value !== boardPostsSort) sortSel.value = boardPostsSort;

    el("board-posts-count").textContent = `${posts.length}개`;
    if (newBtn) {
      newBtn.classList.toggle("hidden", !allowMulti || (state.session && state.session.status !== "active"));
    }

    const sortedPosts = sortBoardPosts(posts);
    const activePid = state.post_id || (state.session && state.session.post_id) || null;
    const totalPages = Math.max(1, Math.ceil(sortedPosts.length / BOARD_POSTS_PAGE_SIZE));
    if (boardPostsPage < 1) boardPostsPage = 1;
    if (boardPostsPage > totalPages) boardPostsPage = totalPages;
    const startIdx = (boardPostsPage - 1) * BOARD_POSTS_PAGE_SIZE;
    const pagePosts = sortedPosts.slice(startIdx, startIdx + BOARD_POSTS_PAGE_SIZE);

    list.innerHTML = "";
    for (const p of pagePosts) {
      const li = document.createElement("li");
      li.className = `board-post-row${p.post_id === activePid ? " active" : ""}`;
      li.addEventListener("click", () => switchPost(p.post_id));

      const left = document.createElement("div");
      left.className = "board-post-left";
      const no = document.createElement("span");
      no.className = "board-post-no";
      no.textContent = `#${p.post_no}`;
      left.appendChild(no);
      if (p.is_gaechu) left.appendChild(makeBadge("★", "badge-gaechu"));
      const title = document.createElement("span");
      title.className = "board-post-title";
      title.textContent = String(p.title || p.topic || "(제목 없음)");
      left.appendChild(title);
      const cnt = document.createElement("span");
      cnt.className = "board-post-cnt";
      cnt.textContent = `[${p.comment_count || 0}]`;
      left.appendChild(cnt);

      const right = document.createElement("div");
      right.className = "board-post-right";
      const actSpan = document.createElement("span");
      actSpan.className = "board-post-active";
      actSpan.textContent = `활동 ${p.active_fighters ?? 0}명`;
      const temp = document.createElement("span");
      const h = typeof p.heat_score === "number" ? p.heat_score : 0;
      const tCls = h >= 70 ? "temp-hot" : h >= 45 ? "temp-warm" : "temp-cool";
      temp.className = `temp-pill ${tCls}`;
      temp.textContent = `${h}°`;
      const nick = document.createElement("span");
      nick.className = "board-post-author";
      nick.textContent = String(p.author_display_nick || "");
      right.appendChild(nick);
      right.appendChild(actSpan);
      right.appendChild(temp);

      li.appendChild(left);
      li.appendChild(right);
      list.appendChild(li);
    }

    const pager = el("board-posts-pager");
    if (pager) {
      pager.classList.toggle("hidden", posts.length === 0);
      pager.innerHTML = "";
      if (posts.length > 0) {
        const makeBtn = (label, targetPage, disabled, active) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = `pager-btn${active ? " active" : ""}`;
          btn.textContent = label;
          btn.disabled = disabled;
          btn.addEventListener("click", () => {
            if (targetPage === boardPostsPage || targetPage < 1 || targetPage > totalPages) return;
            boardPostsPage = targetPage;
            renderBoardPosts(currentState || state);
          });
          return btn;
        };
        pager.appendChild(makeBtn("이전", boardPostsPage - 1, boardPostsPage <= 1, false));
        for (let pg = 1; pg <= totalPages; pg += 1) {
          pager.appendChild(makeBtn(String(pg), pg, false, pg === boardPostsPage));
        }
        pager.appendChild(makeBtn("다음", boardPostsPage + 1, boardPostsPage >= totalPages, false));
        const info = document.createElement("span");
        info.className = "pager-info";
        info.textContent = `${boardPostsPage} / ${totalPages} 페이지`;
        pager.appendChild(info);
      }
    }
  }

  async function postJson(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "요청 실패");
    }
    return data.data;
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      showToast("주소를 복사했습니다.");
    } catch (_) {
      showToast("복사 실패 — 주소를 직접 선택해 주세요.", true);
    }
  }

  function makeBadge(text, cls) {
    const b = document.createElement("span");
    b.className = `badge ${cls}`;
    b.textContent = text;
    return b;
  }

  function matchesFilter(c) {
    if (activeFilter === "op" && !c.is_op) return false;
    if (activeFilter === "host" && !c.is_host) return false;
    if (activeFilter === "user" && !c.is_user) return false;
    if (activeFilter === "hide_deleted" && c.status === "deleted") return false;
    if (nickFilter && c.display_nick !== nickFilter) return false;
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      const hay = `${c.display_nick} ${c.body} ${c.delete_reason || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  }

  function applyFilters() {
    if (!currentState) return;
    let visibleCount = 0;
    for (const c of currentState.comments || []) {
      const node = commentNodes.get(c.id);
      if (!node) continue;
      const show = matchesFilter(c);
      node.classList.toggle("hidden", !show);
      if (show) visibleCount += 1;
    }
    const empty = el("comments-empty");
    if ((currentState.comments || []).length === 0) {
      empty.textContent = "아직 댓글이 없습니다. 곧 유동들이 몰려옵니다.";
      empty.classList.remove("hidden");
    } else if (visibleCount === 0) {
      empty.textContent = "필터/검색 조건에 맞는 댓글이 없습니다.";
      empty.classList.remove("hidden");
    } else {
      empty.classList.add("hidden");
    }
  }

  function buildCommentNode(c, isReply) {
    const row = document.createElement("div");
    row.className = "comment-item";
    row.dataset.cid = String(c.id);
    if (isReply) row.classList.add("is-reply");
    if (c.is_host) row.classList.add("is-host-row");

    const top = document.createElement("div");
    top.className = "comment-top";

    const author = document.createElement("div");
    author.className = "comment-author";
    if (isReply) {
      const arrow = document.createElement("span");
      arrow.textContent = "↳";
      author.appendChild(arrow);
    }
    const nickSpan = document.createElement("span");
    nickSpan.className = "author-nick";
    nickSpan.title = "클릭하면 이 유동 댓글만 보기";
    nickSpan.textContent = String(c.display_nick || "");
    nickSpan.addEventListener("click", () => setNickFilter(nickFilter === c.display_nick ? "" : c.display_nick));
    author.appendChild(nickSpan);
    if (c.is_op) author.appendChild(makeBadge("글쓴이", "badge-op"));
    if (c.is_host) author.appendChild(makeBadge("주딱", "badge-host"));
    if (c.is_user) author.appendChild(makeBadge("유저", "badge-user"));
    if (currentState && currentState.viewer && currentState.viewer.agent_id && c.agent_id === currentState.viewer.agent_id) {
      author.appendChild(makeBadge("나", "badge-me"));
    }

    const timeSpan = document.createElement("span");
    timeSpan.className = "comment-time";
    timeSpan.textContent = `#${c.id} · ${String(c.created_at || "")}`;
    top.appendChild(author);
    top.appendChild(timeSpan);
    row.appendChild(top);

    const bodyDiv = document.createElement("div");
    bodyDiv.dataset.role = "body";
    row.appendChild(bodyDiv);

    const actions = document.createElement("div");
    actions.className = "comment-actions";

    const replyBtn = document.createElement("button");
    replyBtn.type = "button";
    replyBtn.className = "act-btn";
    replyBtn.textContent = "답글";
    replyBtn.addEventListener("click", () => setReplyTarget(c.parent_id || c.id, c.display_nick));
    actions.appendChild(replyBtn);

    const upBtn = document.createElement("button");
    upBtn.type = "button";
    upBtn.className = "act-btn act-up";
    upBtn.dataset.role = "up";
    upBtn.addEventListener("click", async () => {
      try {
        const out = await postJson("/api/user/vote", { target_type: "comment", target_id: c.id, vote_type: "up", nick: userNick(), post_id: currentPostId() });
        showToast(out.already_voted ? "이미 투표한 댓글입니다." : `댓글 #${c.id} 개추 완료`);
      } catch (err) {
        showToast(err.message, true);
      }
    });
    actions.appendChild(upBtn);

    const downBtn = document.createElement("button");
    downBtn.type = "button";
    downBtn.className = "act-btn act-down";
    downBtn.dataset.role = "down";
    downBtn.addEventListener("click", async () => {
      try {
        const out = await postJson("/api/user/vote", { target_type: "comment", target_id: c.id, vote_type: "down", nick: userNick(), post_id: currentPostId() });
        showToast(out.already_voted ? "이미 투표한 댓글입니다." : `댓글 #${c.id} 비추 완료`);
      } catch (err) {
        showToast(err.message, true);
      }
    });
    actions.appendChild(downBtn);

    const repBtn = document.createElement("button");
    repBtn.type = "button";
    repBtn.className = "act-btn act-report";
    repBtn.dataset.role = "report";
    repBtn.textContent = "신고";
    repBtn.addEventListener("click", async () => {
      const reason = await openModal({
        title: `댓글 #${c.id} 신고`,
        desc: `${c.display_nick} 댓글을 완장에게 신고합니다. 사유를 입력해 주세요.`,
        showInput: true,
        placeholder: "예: 도배 / 뇌절 / 규정 위반",
        confirmText: "신고 접수",
      });
      if (!reason || !String(reason).trim()) return;
      try {
        await postJson("/api/user/report", { comment_id: c.id, reason: String(reason).trim(), nick: userNick() });
        showToast(`댓글 #${c.id} 신고 접수 완료`);
      } catch (err) {
        showToast(err.message, true);
      }
    });
    actions.appendChild(repBtn);

    const rtag = document.createElement("span");
    rtag.className = "report-tag hidden";
    rtag.dataset.role = "rtag";
    actions.appendChild(rtag);

    row.appendChild(actions);
    updateCommentNode(row, c);
    return row;
  }

  function updateCommentNode(row, c) {
    const bodyDiv = row.querySelector('[data-role="body"]');
    const isDeleted = c.status === "deleted";
    const expectedText = isDeleted
      ? `완장에 의해 삭제된 댓글입니다. (사유: ${c.delete_reason || "규정 위반"})`
      : String(c.body || "");
    const expectedCls = isDeleted ? "comment-deleted" : "comment-body";
    if (bodyDiv.className !== expectedCls) bodyDiv.className = expectedCls;
    if (bodyDiv.textContent !== expectedText) bodyDiv.textContent = expectedText;

    const upBtn = row.querySelector('[data-role="up"]');
    const upTxt = `개추 ${c.up}`;
    if (upBtn.textContent !== upTxt) upBtn.textContent = upTxt;

    const downBtn = row.querySelector('[data-role="down"]');
    const downTxt = `비추 ${c.down}`;
    if (downBtn.textContent !== downTxt) downBtn.textContent = downTxt;

    const repBtn = row.querySelector('[data-role="report"]');
    repBtn.classList.toggle("hidden", isDeleted);

    const rtag = row.querySelector('[data-role="rtag"]');
    if (c.pending_reports > 0) {
      rtag.textContent = `신고 ${c.pending_reports}건 대기`;
      rtag.classList.remove("hidden");
    } else {
      rtag.classList.add("hidden");
    }
  }

  function syncCommentsIncremental(comments) {
    const container = el("comments-list");
    const wasNearBottom = isNearBottom();
    const addedIds = [];

    // Map replies right after their parent root (or last sibling reply of that root)
    for (const c of comments) {
      const existing = commentNodes.get(c.id);
      if (existing) {
        updateCommentNode(existing, c);
        continue;
      }
      const isReply = Boolean(c.parent_id);
      const node = buildCommentNode(c, isReply);
      commentNodes.set(c.id, node);

      if (isReply) {
        let anchor = commentNodes.get(c.parent_id);
        if (anchor) {
          let cursor = anchor.nextElementSibling;
          while (cursor && cursor.classList.contains("is-reply")) {
            anchor = cursor;
            cursor = cursor.nextElementSibling;
          }
          anchor.insertAdjacentElement("afterend", node);
        } else {
          container.appendChild(node);
        }
      } else {
        container.appendChild(node);
      }

      if (!isFirstRender && !knownCommentIds.has(c.id)) {
        addedIds.push(c.id);
        node.classList.add("flash-new");
        setTimeout(() => node.classList.remove("flash-new"), 1800);
      }
      knownCommentIds.add(c.id);
    }

    applyFilters();

    if (addedIds.length > 0) {
      if (el("chk-autoscroll").checked && wasNearBottom) {
        el("user-comment-form").scrollIntoView({ behavior: "smooth", block: "end" });
      } else {
        unseenCount += addedIds.length;
        updateJumpButton();
      }
    }
    isFirstRender = false;
  }

  function renderAdminPanel(state) {
    const viewer = state.viewer || {};
    const card = el("admin-card");
    const isLocal = Boolean(viewer.is_localhost);
    card.classList.toggle("hidden", !isLocal);
    if (!isLocal) return;

    el("url-local").textContent = viewer.local_url || window.location.origin;
    el("url-bind").textContent = viewer.bind_url || "http://0.0.0.0:8765";

    const s = state.settings || {};
    if (!dialSyncBusy) {
      if (typeof s.comment_delay_sec === "number") {
        el("dial-comment-delay").value = String(s.comment_delay_sec);
        el("val-comment-delay").textContent = `${s.comment_delay_sec}초`;
      }
      if (typeof s.spawn_cooldown_sec === "number") {
        el("dial-spawn-cooldown").value = String(s.spawn_cooldown_sec);
        el("val-spawn-cooldown").textContent = `${s.spawn_cooldown_sec}초`;
      }
      if (typeof s.target_pool_size === "number") {
        el("dial-target-pool").value = String(s.target_pool_size);
        el("val-target-pool").textContent = s.limit_concurrent_only ? `${s.target_pool_size}명 (제약 해제)` : `${s.target_pool_size}명`;
      }
      if (typeof s.max_concurrent_active === "number") {
        el("dial-max-concurrent").value = String(s.max_concurrent_active);
        el("val-max-concurrent").textContent = `${s.max_concurrent_active}명`;
      }
      if (typeof s.max_comment_chars === "number") {
        el("dial-max-chars").value = String(s.max_comment_chars);
        el("val-max-chars").textContent = `${s.max_comment_chars}자`;
      }
      el("chk-auto-recruit").checked = Boolean(s.auto_recruit);
      el("chk-paused").checked = Boolean(s.paused);
      el("chk-limit-concurrent-only").checked = Boolean(s.limit_concurrent_only);
      const mpChk = el("chk-allow-multi-post");
      if (mpChk) mpChk.checked = Boolean(s.allow_multi_post);
      const spiceLabels = { mild: "순한맛", normal: "보통", hardcore: "하드코어" };
      const curSpice = s.spice_level || "hardcore";
      const spiceValEl = el("val-spice-level");
      if (spiceValEl) spiceValEl.textContent = spiceLabels[curSpice] || "하드코어";
      for (const b of document.querySelectorAll("[data-spice]")) {
        b.classList.toggle("active", b.dataset.spice === curSpice);
      }
    }
  }

  function renderState(state) {
    currentState = state;
    if (!selectedPostId && state.post_id) selectedPostId = state.post_id;
    const s = state.session;
    const st = state.stats;
    const cfg = state.settings || {};

    renderBoardPosts(state);

    const viewer = state.viewer || {};
    const myIpPill = el("my-ip-pill");
    const nickInput = el("user-nick");
    if (viewer.locked_nick && viewer.display_nick) {
      const isBanned = viewer.status === "banned";
      myIpPill.textContent = isBanned ? `차단됨 · ${viewer.display_nick}` : `내 IP: ${viewer.display_nick}`;
      myIpPill.className = `pill pill-myip${isBanned ? " banned" : ""}`;
      nickInput.value = viewer.display_nick;
      nickInput.readOnly = true;
      nickInput.classList.add("nick-locked");
      nickInput.title = "외부 접속자에게 자동 부여된 고유 유동 프로필입니다.";
      nickInitialized = true;
    } else {
      myIpPill.classList.add("hidden");
      nickInput.readOnly = false;
      nickInput.classList.remove("nick-locked");
      nickInput.title = "로컬호스트 닉네임 (변경 가능)";
      if (!nickInitialized && viewer.default_nick) {
        nickInput.value = viewer.default_nick;
        nickInitialized = true;
      }
    }

    document.title = `${s.gallery_name} - ${s.title || s.topic}`;
    el("gallery-title").textContent = String(s.gallery_name || "");
    el("gallery-type").textContent = String(s.gallery_type || "");

    const isLive = s.status === "active";
    if (!serverShutDown) {
      const pill = el("live-pill");
      if (!isLive) {
        pill.textContent = "떡밥 식음 · 종료";
        pill.className = "pill pill-ended";
      } else if (cfg.paused) {
        pill.textContent = "일시정지";
        pill.className = "pill pill-ended";
      } else {
        pill.textContent = "LIVE 리젠 중";
        pill.className = "pill pill-live";
      }
    }
    const boardActive = st.board_active_fighters ?? st.active_fighters ?? 0;
    const postActive = st.post_active_fighters ?? boardActive;
    const isMultiMode = Boolean(cfg.allow_multi_post || (state.posts && state.posts.length > 1));
    if (isMultiMode) {
      el("top-active").textContent = st.active_visitors > 0
        ? `이 글 ${postActive}명 · 게시판 ${boardActive}명 · 외부 ${st.active_visitors}명`
        : `이 글 ${postActive}명 · 게시판 ${boardActive}명`;
    } else {
      el("top-active").textContent = st.active_visitors > 0
        ? `활성 유동 ${boardActive}명 · 외부 ${st.active_visitors}명`
        : `활성 유동 ${boardActive}명`;
    }

    el("gaechu-badge").classList.toggle("hidden", !s.is_gaechu);
    el("post-title").textContent = String(s.title || s.topic || "");
    el("post-author").textContent = String(s.op_display_nick || "ㅇㅇ(준비중)");
    el("post-time").textContent = String(s.created_at || "");
    el("post-body").textContent = String(s.body || "글쓴이(OP)가 떡밥을 작성 중입니다...");

    const ctxBox = el("post-context-box");
    if (ctxBox) {
      const ctx = state.context || {};
      ctxBox.innerHTML = "";
      if (ctx.has_context) {
        ctxBox.classList.remove("hidden");
        ctxBox.style.marginTop = "12px";
        ctxBox.style.padding = "10px 12px";
        ctxBox.style.borderRadius = "6px";
        ctxBox.style.border = "1px solid rgba(128,128,128,0.28)";
        ctxBox.style.fontSize = "12px";
        const hdr = document.createElement("div");
        hdr.style.fontWeight = "600";
        hdr.style.marginBottom = "6px";
        const dirCount = (ctx.dirs || []).length;
        const fileTotal = (ctx.dirs || []).reduce((acc, d) => acc + (d.file_count || 0), 0);
        const imgCount = (ctx.images || []).length;
        hdr.textContent = `참고 컨텍스트 (READ-ONLY) · 폴더 ${dirCount}개(${fileTotal}파일) · 이미지 ${imgCount}개`;
        ctxBox.appendChild(hdr);
        if (ctx.note) {
          const noteEl = document.createElement("div");
          noteEl.style.opacity = "0.85";
          noteEl.style.marginBottom = "6px";
          noteEl.textContent = String(ctx.note);
          ctxBox.appendChild(noteEl);
        }
        if (imgCount > 0) {
          const row = document.createElement("div");
          row.style.display = "flex";
          row.style.flexWrap = "wrap";
          row.style.gap = "8px";
          for (const im of ctx.images || []) {
            const img = document.createElement("img");
            img.src = String(im.url || "");
            img.alt = String(im.name || "context image");
            img.title = String(im.name || "");
            img.style.maxWidth = "200px";
            img.style.maxHeight = "140px";
            img.style.borderRadius = "4px";
            img.style.border = "1px solid rgba(128,128,128,0.3)";
            row.appendChild(img);
          }
          ctxBox.appendChild(row);
        }
      } else {
        ctxBox.classList.add("hidden");
      }
    }

    el("paused-banner").classList.toggle("hidden", !(isLive && cfg.paused));
    const endedBanner = el("post-ended-banner");
    if (!isLive) {
      endedBanner.textContent = `이 글은 리젠이 종료되었습니다. 사유: ${s.end_reason || "떡밥 종료"}`;
      endedBanner.classList.remove("hidden");
    } else {
      endedBanner.classList.add("hidden");
    }

    el("post-up-count").textContent = s.up;
    el("post-down-count").textContent = s.down;
    el("meta-up").textContent = s.up;
    el("meta-comments").textContent = st.comment_count;
    el("comments-total").textContent = st.comment_count;

    const rpPill = el("pending-reports-pill");
    if (st.pending_reports > 0) {
      rpPill.textContent = `대기 신고 ${st.pending_reports}`;
      rpPill.classList.remove("hidden");
    } else {
      rpPill.classList.add("hidden");
    }

    syncCommentsIncremental(state.comments || []);
    renderAdminPanel(state);

    el("stat-active").textContent = isMultiMode ? postActive : boardActive;
    const activeLabelEl = el("stat-active-label");
    if (activeLabelEl) {
      activeLabelEl.textContent = isMultiMode ? `이 글 활동 (게시판 ${boardActive}명)` : "활성 유동";
    }
    el("stat-retired").textContent = st.retired_fighters;
    el("stat-banned").textContent = st.banned_fighters;
    el("stat-reports").textContent = st.pending_reports;

    let heat = 0;
    let heatText = "완전히 식음";
    const vit = state.post_vitality || state.vitality || null;
    if (isLive) {
      if (vit && typeof vit.heat_score === "number") {
        heat = vit.heat_score;
        const repPct = Math.round((vit.repetition_score ?? 0) * 100);
        if (cfg.paused) heatText = "일시정지";
        else if (vit.phase === "reignited") heatText = `재점화 중 (${heat}°, 반복 ${repPct}%)`;
        else if (vit.phase === "blazing") heatText = `활활 타는 중 (${heat}°, 반복 ${repPct}%)`;
        else if (vit.phase === "active") heatText = `꾸준히 리젠 중 (${heat}°, 반복 ${repPct}%)`;
        else if (vit.phase === "cooling") heatText = `식어가는 중 (${heat}°, 반복 ${repPct}%)`;
        else heatText = `자연 소멸 단계 (${heat}°, 반복 ${repPct}%)`;
      } else {
        const totalOut = st.bored_fighters + st.banned_fighters;
        heat = Math.max(10, Math.min(100, Math.round(100 - totalOut * 12 + Math.min(st.comment_count, 25) * 1.2)));
        if (st.active_fighters === 0) heat = 5;
        heatText = cfg.paused ? "일시정지" : (heat >= 75 ? "활활 타는 중" : heat >= 45 ? "꾸준히 리젠 중" : "식어가는 중");
      }
    }
    el("heat-fill").style.width = `${heat}%`;
    el("heat-text").textContent = heatText;

    const bWrap = el("board-heat-wrap");
    const bVit = state.board_vitality || null;
    const showBoardHeat = Boolean(cfg.allow_multi_post || (state.posts && state.posts.length > 1));
    if (bWrap) {
      bWrap.classList.toggle("hidden", !showBoardHeat);
      if (showBoardHeat && bVit && typeof bVit.heat_score === "number") {
        const bh = bVit.heat_score;
        const ap = bVit.active_post_count ?? 0;
        const phaseMap = { blazing: "활활", active: "활성", cooling: "식는 중", dying: "소멸", reignited: "재점화" };
        el("board-heat-fill").style.width = `${bh}%`;
        el("board-heat-text").textContent = `${phaseMap[bVit.phase] || bVit.phase} (${bh}°, 활성 글 ${ap}개)`;
      }
    }

    const spiceMap = { mild: "순한맛", normal: "보통", hardcore: "하드코어" };
    const capTxt = cfg.limit_concurrent_only
      ? "동시활성만 제약"
      : `상한 ${cfg.target_pool_size ?? 6}명${vit && typeof vit.effective_pool_cap === "number" ? `(현재 ${vit.effective_pool_cap})` : ""}`;
    el("pacing-summary").textContent = `댓글 간격 ${cfg.comment_delay_sec ?? 6}초 · 글자 ${cfg.max_comment_chars ?? 220}자 · ${capTxt} · 동시 ${cfg.max_concurrent_active ?? 6}명 · ${spiceMap[cfg.spice_level] || "하드코어"}`;

    const rosterEl = el("roster-list");
    rosterEl.innerHTML = "";
    for (const a of state.roster || []) {
      const li = document.createElement("li");
      const left = document.createElement("span");
      left.className = "roster-nick";
      left.textContent = String(a.display_nick || "");
      left.title = "클릭하면 이 유동 댓글만 필터";
      left.addEventListener("click", () => setNickFilter(nickFilter === a.display_nick ? "" : a.display_nick));
      if (a.is_host) left.appendChild(makeBadge("주딱", "badge-host"));
      else if (a.is_op) left.appendChild(makeBadge("글쓴이", "badge-op"));
      else if (a.is_visitor) left.appendChild(makeBadge("외부", "badge-user"));
      if (viewer.agent_id && a.agent_id === viewer.agent_id) left.appendChild(makeBadge("나", "badge-me"));

      const right = document.createElement("span");
      if (a.status === "active") {
        right.className = "st-badge st-active";
        right.textContent = "활동 중";
      } else if (a.status === "retired") {
        right.className = "st-badge st-retired";
        right.textContent = a.bored ? "식음 퇴장" : "퇴역";
      } else {
        right.className = "st-badge st-banned";
        right.textContent = "차단됨";
      }
      if (a.reason) right.title = a.reason;
      li.appendChild(left);
      li.appendChild(right);
      rosterEl.appendChild(li);
    }

    const eventEl = el("event-list");
    eventEl.innerHTML = "";
    for (const ev of state.events || []) {
      const li = document.createElement("li");
      const t = document.createElement("span");
      t.className = "event-time";
      t.textContent = `[${shortTime(ev.created_at)}]`;
      const txt = document.createElement("span");
      if (ev.event_type.startsWith("mod_") || ev.event_type === "report") txt.className = "event-mod";
      else if (ev.event_type === "agent_retire") txt.className = "event-retire";
      else if (ev.event_type === "gaechu") txt.className = "event-gaechu";
      txt.textContent = String(ev.summary || "");
      li.appendChild(t);
      li.appendChild(txt);
      eventEl.appendChild(li);
    }
  }

  async function saveAdminSettings(partial) {
    dialSyncBusy = true;
    try {
      const out = await postJson("/api/admin/settings", partial);
      if (currentState) currentState.settings = out.settings;
      showToast("다이얼 설정 적용 완료");
    } catch (err) {
      showToast(err.message, true);
    } finally {
      dialSyncBusy = false;
    }
  }

  function setConnStatus(ok, text) {
    const p = el("conn-pill");
    p.textContent = text;
    p.className = `pill pill-conn ${ok ? "ok" : "warn"}`;
  }

  async function refreshFallback() {
    try {
      const qs = selectedPostId ? `?post_id=${encodeURIComponent(String(selectedPostId))}` : "";
      const res = await fetch(`/api/state${qs}`, { cache: "no-store" });
      const data = await res.json();
      if (data.ok) renderState(data.data);
    } catch (_) {}
  }

  function markServerShutdown(msg) {
    if (serverShutDown) return;
    serverShutDown = true;
    if (eventSource) {
      try { eventSource.close(); } catch (_) {}
      eventSource = null;
    }
    setConnStatus(false, "서버 종료됨");
    const livePill = el("live-pill");
    livePill.textContent = "서버 종료됨";
    livePill.className = "pill pill-ended";
    const endedBanner = el("post-ended-banner");
    endedBanner.textContent = msg || "로컬 관리자가 서버를 종료했습니다.";
    endedBanner.classList.remove("hidden");
    const shutBtn = el("btn-server-shutdown");
    if (shutBtn) shutBtn.disabled = true;
  }

  function startStream() {
    if (!window.EventSource) {
      setConnStatus(true, "폴링 중");
      setInterval(() => { if (!serverShutDown) refreshFallback(); }, 1500);
      return;
    }
    const qs = selectedPostId ? `?post_id=${encodeURIComponent(String(selectedPostId))}` : "";
    const es = new EventSource(`/api/stream${qs}`);
    eventSource = es;
    es.onopen = () => { if (!serverShutDown) setConnStatus(true, "실시간 연결됨"); };
    es.addEventListener("state", (ev) => {
      if (serverShutDown) return;
      setConnStatus(true, "실시간 연결됨");
      try { renderState(JSON.parse(ev.data)); } catch (_) {}
    });
    es.addEventListener("shutdown", (ev) => {
      let msg = "로컬 관리자가 서버를 종료했습니다.";
      try {
        const data = JSON.parse(ev.data);
        if (data && data.message) msg = data.message;
      } catch (_) {}
      markServerShutdown(msg);
    });
    es.onerror = () => {
      if (!serverShutDown) setConnStatus(false, "재연결 중...");
    };
  }

  // Filters & search
  for (const chip of el("filter-chips").querySelectorAll(".chip")) {
    chip.addEventListener("click", () => {
      for (const c of el("filter-chips").querySelectorAll(".chip")) c.classList.remove("active");
      chip.classList.add("active");
      activeFilter = chip.dataset.filter || "all";
      applyFilters();
    });
  }
  el("comment-search").addEventListener("input", (e) => {
    searchQuery = e.target.value.trim();
    applyFilters();
  });

  // Post voting
  el("btn-post-up").addEventListener("click", async () => {
    try {
      const out = await postJson("/api/user/vote", { target_type: "post", target_id: currentPostId() || 0, post_id: currentPostId(), vote_type: "up", nick: userNick() });
      showToast(out.already_voted ? "이미 이 글에 투표했습니다." : "게시글 개추 완료!");
    } catch (err) { showToast(err.message, true); }
  });
  el("btn-post-down").addEventListener("click", async () => {
    try {
      const out = await postJson("/api/user/vote", { target_type: "post", target_id: currentPostId() || 0, post_id: currentPostId(), vote_type: "down", nick: userNick() });
      showToast(out.already_voted ? "이미 이 글에 투표했습니다." : "게시글 비추 완료!");
    } catch (err) { showToast(err.message, true); }
  });

  const newPostBtn = el("btn-new-post");
  if (newPostBtn) {
    newPostBtn.addEventListener("click", async () => {
      const title = await openModal({
        title: "새 게시글 작성",
        desc: "게시판에 올릴 새 떡밥 제목을 입력하세요.",
        showInput: true,
        placeholder: "예: 야식으로 라면 vs 치킨 뭐가 나음?",
        confirmText: "다음",
      });
      if (!title || !String(title).trim()) return;
      const body = await openModal({
        title: "새 게시글 본문",
        desc: `제목: ${String(title).trim()} — 짧은 본문을 입력하세요.`,
        showInput: true,
        placeholder: "유동들 어그로 끌릴 만한 본문...",
        confirmText: "글 등록",
      });
      if (!body || !String(body).trim()) return;
      try {
        const out = await postJson("/api/user/post", {
          title: String(title).trim(),
          body: String(body).trim(),
          nick: userNick(),
        });
        showToast(`새 글 #${out.post_no} 등록 완료!`);
        boardPostsPage = boardPostsSort === "oldest"
          ? Math.max(1, Math.ceil((((currentState && currentState.posts ? currentState.posts.length : 0) + 1)) / BOARD_POSTS_PAGE_SIZE))
          : 1;
        switchPost(out.post_id);
      } catch (err) { showToast(err.message, true); }
    });
  }

  const sortSelEl = el("board-posts-sort");
  if (sortSelEl) {
    sortSelEl.value = boardPostsSort;
    sortSelEl.addEventListener("change", (e) => {
      const val = String(e.target.value || "newest");
      boardPostsSort = VALID_POST_SORTS.has(val) ? val : "newest";
      localStorage.setItem("dc_gallery_post_sort", boardPostsSort);
      boardPostsPage = 1;
      if (currentState) renderBoardPosts(currentState);
    });
  }

  // Scroll & composer helpers
  el("btn-scroll-top").addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  el("btn-scroll-bottom").addEventListener("click", () => {
    el("user-comment-form").scrollIntoView({ behavior: "smooth", block: "end" });
    el("user-comment-body").focus();
  });
  el("btn-cancel-reply").addEventListener("click", () => setReplyTarget(null));
  el("user-comment-body").addEventListener("input", (e) => {
    el("char-counter").textContent = `${e.target.value.length}자`;
  });
  el("user-comment-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = el("user-comment-body").value.trim();
    if (!body) { showToast("댓글 내용을 입력하세요.", true); return; }
    try {
      await postJson("/api/user/comment", { body, parent_id: replyTargetId, post_id: currentPostId(), nick: userNick() });
      el("user-comment-body").value = "";
      el("char-counter").textContent = "0자";
      setReplyTarget(null);
      showToast("댓글 등록 완료!");
    } catch (err) { showToast(err.message, true); }
  });
  el("user-comment-body").addEventListener("keydown", (e) => {
    if (e.ctrlKey && e.key === "Enter") el("user-comment-form").requestSubmit();
  });

  // Localhost-only Admin & Dials wiring
  el("btn-copy-local").addEventListener("click", () => copyText(el("url-local").textContent));
  el("btn-copy-bind").addEventListener("click", () => copyText(el("url-bind").textContent));
  el("dial-comment-delay").addEventListener("input", (e) => {
    el("val-comment-delay").textContent = `${e.target.value}초`;
  });
  el("dial-comment-delay").addEventListener("change", (e) => saveAdminSettings({ comment_delay_sec: Number(e.target.value) }));

  el("dial-spawn-cooldown").addEventListener("input", (e) => {
    el("val-spawn-cooldown").textContent = `${e.target.value}초`;
  });
  el("dial-spawn-cooldown").addEventListener("change", (e) => saveAdminSettings({ spawn_cooldown_sec: Number(e.target.value) }));

  el("dial-target-pool").addEventListener("input", (e) => {
    const only = el("chk-limit-concurrent-only").checked;
    el("val-target-pool").textContent = only ? `${e.target.value}명 (제약 해제)` : `${e.target.value}명`;
  });
  el("dial-target-pool").addEventListener("change", (e) => saveAdminSettings({ target_pool_size: Number(e.target.value) }));

  el("dial-max-concurrent").addEventListener("input", (e) => {
    el("val-max-concurrent").textContent = `${e.target.value}명`;
  });
  el("dial-max-concurrent").addEventListener("change", (e) => saveAdminSettings({ max_concurrent_active: Number(e.target.value) }));

  el("dial-max-chars").addEventListener("input", (e) => {
    el("val-max-chars").textContent = `${e.target.value}자`;
  });
  el("dial-max-chars").addEventListener("change", (e) => saveAdminSettings({ max_comment_chars: Number(e.target.value) }));

  for (const btn of document.querySelectorAll(".btn-preset")) {
    btn.addEventListener("click", () => {
      if (btn.dataset.delay !== undefined) {
        const v = Number(btn.dataset.delay);
        el("dial-comment-delay").value = String(v);
        el("val-comment-delay").textContent = `${v}초`;
        saveAdminSettings({ comment_delay_sec: v });
      } else if (btn.dataset.chars !== undefined) {
        const v = Number(btn.dataset.chars);
        el("dial-max-chars").value = String(v);
        el("val-max-chars").textContent = `${v}자`;
        saveAdminSettings({ max_comment_chars: v });
      } else if (btn.dataset.pool !== undefined) {
        const v = Number(btn.dataset.pool);
        el("dial-target-pool").value = String(v);
        const only = el("chk-limit-concurrent-only").checked;
        el("val-target-pool").textContent = only ? `${v}명 (제약 해제)` : `${v}명`;
        saveAdminSettings({ target_pool_size: v });
      } else if (btn.dataset.concurrent !== undefined) {
        const v = Number(btn.dataset.concurrent);
        el("dial-max-concurrent").value = String(v);
        el("val-max-concurrent").textContent = `${v}명`;
        saveAdminSettings({ max_concurrent_active: v });
      } else if (btn.dataset.spice !== undefined) {
        const v = String(btn.dataset.spice);
        const spiceLabels = { mild: "순한맛", normal: "보통", hardcore: "하드코어" };
        if (el("val-spice-level")) el("val-spice-level").textContent = spiceLabels[v] || v;
        for (const b of document.querySelectorAll("[data-spice]")) {
          b.classList.toggle("active", b.dataset.spice === v);
        }
        saveAdminSettings({ spice_level: v });
      }
    });
  }

  el("chk-auto-recruit").addEventListener("change", (e) => saveAdminSettings({ auto_recruit: e.target.checked }));
  el("chk-paused").addEventListener("change", (e) => saveAdminSettings({ paused: e.target.checked }));
  el("chk-limit-concurrent-only").addEventListener("change", (e) => {
    const poolVal = el("dial-target-pool").value;
    el("val-target-pool").textContent = e.target.checked ? `${poolVal}명 (제약 해제)` : `${poolVal}명`;
    saveAdminSettings({ limit_concurrent_only: e.target.checked });
  });
  const mpChkEl = el("chk-allow-multi-post");
  if (mpChkEl) {
    mpChkEl.addEventListener("change", (e) => saveAdminSettings({ allow_multi_post: e.target.checked }));
  }

  el("btn-spawn-request").addEventListener("click", async () => {
    const note = await openModal({
      title: "새 유동 투입 요청",
      desc: "투입할 유동의 입장/성격 힌트를 입력하세요. 비워두면 랜덤 야생 유동이 들어옵니다.",
      showInput: true,
      placeholder: "예: Rust 파 분탕 / Kotlin 타입이론 허세충",
      confirmText: "투입 요청",
    });
    if (note === null) return;
    try {
      await postJson("/api/user/control", { action: "spawn_request", note: String(note).trim(), nick: userNick() });
      showToast("새 유동 투입 요청 전송 완료");
    } catch (err) { showToast(err.message, true); }
  });

  el("btn-stop-request").addEventListener("click", async () => {
    const ok = await openModal({
      title: "떡밥 종료 요청",
      desc: "현재 갤러리 떡밥의 리젠 종료를 요청할까요?",
      confirmText: "종료 요청",
    });
    if (!ok) return;
    try {
      await postJson("/api/user/control", { action: "stop_request", note: "로컬 관리자 종료 버튼 클릭", nick: userNick() });
      showToast("떡밥 종료 요청 전송 완료");
    } catch (err) { showToast(err.message, true); }
  });

  const attachCtxBtn = el("btn-attach-context");
  if (attachCtxBtn) {
    attachCtxBtn.addEventListener("click", async () => {
      const raw = await openModal({
        title: "읽기 전용 컨텍스트 첨부",
        desc: "참고할 로컬 폴더 또는 이미지 절대경로를 입력하세요. 'clear' 입력 시 첨부를 비웁니다. (100% READ-ONLY)",
        showInput: true,
        placeholder: "예: C:\\path\\to\\repo 또는 C:\\path\\to\\shot.png",
        confirmText: "적용",
      });
      if (raw === null || !String(raw).trim()) return;
      const val = String(raw).trim();
      try {
        if (val.toLowerCase() === "clear") {
          await postJson("/api/admin/context", { clear: true });
          showToast("컨텍스트 첨부를 비웠습니다.");
        } else if (/\.(png|jpe?g|webp|gif)$/i.test(val)) {
          await postJson("/api/admin/context", { context_images: [val] });
          showToast("읽기 전용 이미지 컨텍스트 첨부 완료");
        } else {
          await postJson("/api/admin/context", { context_dirs: [val] });
          showToast("읽기 전용 폴더 컨텍스트 첨부 완료");
        }
      } catch (err) { showToast(err.message, true); }
    });
  }

  el("btn-server-shutdown").addEventListener("click", async () => {
    const ok = await openModal({
      title: "서버 완전 종료",
      desc: "웹 갤러리 서버 프로세스를 완전히 종료합니다. 종료 후에는 모든 로컬/외부 접속이 끊어집니다. 계속할까요?",
      confirmText: "완전 종료",
    });
    if (!ok) return;
    try {
      await postJson("/api/admin/shutdown", {});
      markServerShutdown("서버가 완전히 종료되었습니다. 다시 열려면 스킬에서 서버를 재실행하세요.");
      showToast("서버 완전 종료 명령을 전송했습니다.");
    } catch (err) { showToast(err.message, true); }
  });

  refreshFallback();
  startStream();
})();
