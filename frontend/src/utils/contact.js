/**
 * 联系方式相关的公共逻辑（第 524 批）
 * ============================================================================
 * 为什么单独抽出来：
 *
 * 「邮箱」在页脚、关于页、帮助中心三处出现，且都用了 `mailto:` 链接。问题在于：
 * Windows 上没配默认邮件客户端时，点击 `mailto:` 是**静默失败**的 —— 不报错、
 * 不弹窗、页面毫无反应，用户只会认为"链接坏了"（帮助中心就是这么被反馈的）。
 *
 * 所以三处统一改成「先复制到剪贴板并提示，再尝试唤起邮件客户端」。
 * 复制逻辑（含非 https 环境的兜底）只写这一份，避免三处各写一遍、行为不一致。
 */

/** 对外公开的联系邮箱（页脚 / 关于页 / 隐私政策 / 用户协议 均以此为准） */
export const CONTACT_EMAIL = '2053588053@qq.com';

/**
 * 复制文本到剪贴板
 *
 * @param {string} text
 * @returns {Promise<boolean>} 是否复制成功
 *
 * 优先用 `navigator.clipboard`（需要 https 或 localhost）；不可用时退回
 * 「隐藏 textarea + execCommand('copy')」，这条老路在 http 和内嵌浏览器里仍然有效。
 */
export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // 忽略，走下面的兜底
  }

  try {
    const el = document.createElement('textarea');
    el.value = text;
    el.setAttribute('readonly', '');
    el.style.position = 'fixed';
    el.style.top = '-1000px';
    el.style.opacity = '0';
    document.body.appendChild(el);
    el.select();
    const ok = document.execCommand('copy');
    el.remove();
    return ok;
  } catch {
    return false;
  }
}
