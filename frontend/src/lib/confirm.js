let dialogStack = [];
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
    return dialogStack[dialogStack.length - 1] || null;
  },
  confirm({ title = 'ยืนยันการดำเนินการ', message, confirmText = 'ยืนยัน', cancelText = 'ยกเลิก', danger = false }) {
    const trigger = typeof document !== 'undefined' ? document.activeElement : null;
    return new Promise((resolve) => {
      let resolved = false;
      const dialogItem = {
        title,
        message,
        confirmText,
        cancelText,
        danger,
        trigger,
        close: (result) => {
          if (resolved) return;
          resolved = true;
          dialogStack = dialogStack.filter((d) => d !== dialogItem);
          notify();
          if (!result && trigger && typeof trigger.focus === 'function') {
            setTimeout(() => trigger.focus(), 10);
          }
          resolve(Boolean(result));
        },
      };
      dialogStack.push(dialogItem);
      notify();
    });
  },
  clear() {
    const items = [...dialogStack];
    dialogStack = [];
    notify();
    items.forEach((item) => item.close(false));
  },
};

export function confirmModal(options) {
  if (typeof options === 'string') {
    return confirmStore.confirm({ message: options });
  }
  return confirmStore.confirm(options || {});
}
