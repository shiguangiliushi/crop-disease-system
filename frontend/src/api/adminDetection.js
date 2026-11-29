/**
 * 控制台的「识别记录」（第 172 批）
 *
 * 对应后端 `api/views_detections_admin.py`：
 *   · 列表 / 统计：需要 **USER_ADMIN** 能力（识别记录里带用户身份与上传的图片，
 *     与「用户管理」同档）；
 *   · 删除（不可逆，连图片文件一起删）：**仅全权管理员** —— 前端不给非全权管理员
 *     画那个按钮，后端也会 403。
 *
 * 路径是 `/admin/detections/`，与农户端的 `/history/` 不是一回事：
 * 那边只回**当前用户自己的**记录。
 */
import http from './http';

/**
 * 识别记录列表 + 统计
 *
 * @param {object} params
 *   `page` / `page_size`        分页
 *   `search`                    用户名 / 识别结果 / 病害名
 *   `user` / `pest`             只看某个用户 / 某个病害词条
 *   `matched`                   `false` → 只看**没匹配到词条**的（最值得人工看的一批）
 *   `confidence_min/max`        置信度区间（0~1）
 *   `date_from` / `date_to`     `YYYY-MM-DD`（含当天）
 *   `ordering`                  `-timestamp`（默认）/ `confidence` / `-confidence` …
 */
export function fetchAdminDetections(params = {}) {
  return http.get('/admin/detections/', { params }).then((res) => res.data);
}

/** 删除一条识别记录（仅全权管理员；行与图片文件一起删，不可恢复） */
export function deleteAdminDetection(id) {
  return http.delete(`/admin/detections/${id}/`).then((res) => res.data);
}

export default {
  fetchAdminDetections, deleteAdminDetection, labelAdminDetection, labelAdminDetections,
};

/**
 * 把一条识别记录标成训练样本（第 471 批）
 *
 * @param {number} id 识别记录 id
 * @param {{is_correct: boolean, corrected_pest_id?: number, note?: string}} payload
 *   `is_correct=false` 时**必须**带 `corrected_pest_id` —— 只说错了不说对的是什么，
 *   对训练没有增量信息（与 `Feedback.is_trainable` 的口径一致）。
 * @returns {Promise<object>} `{id, created, trainable, verify_status, corrected_pest}`
 */
export function labelAdminDetection(id, payload = {}) {
  return http.post(`/admin/detections/${id}/label/`, payload).then((res) => res.data);
}

/**
 * 批量标注（第 482 批）
 *
 * @param {number[]} ids 识别记录 id（最多 100）
 * @param {{is_correct: boolean, corrected_pest_id?: number, note?: string}} payload
 * @returns {Promise<{updated: number, skipped: object[], trainable: number}>}
 */
export function labelAdminDetections(ids, payload = {}) {
  return http.post('/admin/detections/label-batch/', { ids, ...payload }).then((res) => res.data);
}
