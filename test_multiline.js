(() => {
  'use strict';

  const state = {
    config: null,
    locales: { hu: null, en: null },
    lang: 'hu',
    snapshot: null,
    profile: null,
    grades: [],
    incidents: [],
    ws: null,
    wsConnected: false,
    reconnectTimer: null,
    lastFlashAt: 0,
    topZIndex: 20,
    dismissedReminderIds: new Set(),
    pending: {
      delayReason: false,
      customStop: false,
      incident: false,
      grade: false,
      resolve: false,
      settings: false,
      profileReset: false,
      reminderDismiss: false,
    },
  };

  const $ = (id) => document.getElementById(id);

  function init() {
    console.log('init');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();