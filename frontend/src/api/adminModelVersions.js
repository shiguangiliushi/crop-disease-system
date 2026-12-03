/**
 * 模型版本管理接口（第 532 批）
 *
 * 只有两个动作：列出版本、切换线上版本。**登记**仍走命令行
 * （`manage.py register_model_version`）—— 它要算权重与类别指纹，命令行更合适。
 */
import http from './http';

export function fetchModelVersions() {
  return http.get('/admin/model-versions/').then((res) => res.data);
}

export function activateModelVersion(id) {
  return http.post(`/admin/model-versions/${id}/activate/`).then((res) => res.data);
}
