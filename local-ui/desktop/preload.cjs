'use strict';
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('academicDesktop', {
  isDesktop: true,
  platform: process.platform,
  versions: {
    app: process.env.AE_APP_VERSION || '',
    electron: process.versions.electron,
    chrome: process.versions.chrome,
  },
  /** Ask the OS folder picker, switch workspace, restart local servers. */
  chooseWorkspace: () => ipcRenderer.invoke('ae:choose-workspace'),
  createWorkspace: () => ipcRenderer.invoke('ae:create-workspace'),
  /** Reveal a path (defaults to the workspace) in Finder/Explorer/files. */
  revealPath: (p) => ipcRenderer.invoke('ae:reveal-path', p || ''),
  workspace: () => ipcRenderer.invoke('ae:workspace'),
  openExternal: (url) => ipcRenderer.invoke('ae:open-external', url),
  /** Native-menu actions (⌘K palette, ⌘J preview) forwarded to the web UI. */
  onMenuAction: (cb) => {
    const listener = (_evt, action) => cb(action);
    ipcRenderer.on('ae:menu-action', listener);
    return () => ipcRenderer.removeListener('ae:menu-action', listener);
  },
  /** Splash screen stage updates from the main process. */
  onStage: (cb) => {
    const listener = (_evt, stage) => cb(stage);
    ipcRenderer.on('ae:stage', listener);
    return () => ipcRenderer.removeListener('ae:stage', listener);
  },
});

// Lets the web UI style itself for a desktop titlebar (traffic-light inset).
window.addEventListener('DOMContentLoaded', () => {
  document.documentElement.classList.add('is-desktop', 'platform-' + process.platform);
}, { once: true });
