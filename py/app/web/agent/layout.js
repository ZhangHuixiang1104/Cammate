/** Owns viewport and scroll behavior only; has no auth, API or conversation state. */
export function installWorkspaceLayout() {
  const scroller = document.getElementById('conversation-scroll');
  const jump = document.getElementById('new-replies');
  const goal = document.getElementById('goal');
  let pinned = true,
    frame = 0,
    lastAnswer = "",
    programmatic = false;
  const nearBottom = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 90;
  const tail = () => {
    scroller.scrollTop = scroller.scrollHeight;
    jump.classList.add('hidden');
    pinned = true;
  };
  const resized = () => {
    document.documentElement.style.setProperty('--viewport-height', `${window.visualViewport?.height||window.innerHeight}px`);
  };
  const contentChanged = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const replies = scroller.querySelectorAll('.assistant-turn'),
        latest = replies[replies.length - 1];
      const key = latest ? `${latest.dataset.runId}:${latest.querySelector('.answer-summary')?.textContent}` : '';
      if (pinned && latest && key !== lastAnswer) {
        lastAnswer = key;
        programmatic = true;
        scroller.scrollTop += latest.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 12;
        jump.classList.add('hidden');
        requestAnimationFrame(() => {
          programmatic = false;
        });
      } else if (pinned) tail();
      else jump.classList.remove('hidden');
    });
  };
  const onScroll = () => {
    if (programmatic) return;
    pinned = nearBottom();
    if (pinned) jump.classList.add('hidden');
  };
  scroller.addEventListener('scroll', onScroll, {
    passive: true
  });
  jump.onclick = tail;
  window.addEventListener('resize', resized);
  window.visualViewport?.addEventListener('resize', resized);
  resized();
  const observer = new MutationObserver(contentChanged);
  ['messages', 'plan', 'history-detail', 'job-card'].forEach(id => observer.observe(document.getElementById(id), {
    childList: true,
    subtree: true,
    characterData: true
  }));
  const grow = () => {
    goal.style.height = 'auto';
    goal.style.height = `${Math.min(130,Math.max(42,goal.scrollHeight))}px`;
  };
  goal.addEventListener('input', grow);
  contentChanged();
  window.addEventListener('pagehide', () => {
    observer.disconnect();
    cancelAnimationFrame(frame);
    window.removeEventListener('resize', resized);
    window.visualViewport?.removeEventListener('resize', resized);
    goal.removeEventListener('input', grow);
  }, {
    once: true
  });
}
