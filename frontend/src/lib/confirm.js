// 1. Create lib/confirm.js
let currentDialog = null;
const listeners = new Set();

function notify() {
  listeners.forEach((listener) => listener());
}

export const confirmStore = {
  subscribe(listener) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  get() {
    return currentDialog;
  },
  confirm({ title = 'ยืนยันการดำเนินการ', message, confirmText = 'ยืนยัน', cancelText = 'ยกเลิก', danger = false }) {
    return new Promise((resolve) => {
      currentDialog = {
        title,
        message,
        confirmText,
        cancelText,
        danger,
        close: (result) => {
          currentDialog = null;
          notify();
          resolve(result);
        },
      };
      notify();
    });
  },
};

export function confirmModal(options) {
  if (typeof options === 'string') {
    return confirmStore.confirm({ message: options });
  }
  return confirmStore.confirm(options || {});
}
