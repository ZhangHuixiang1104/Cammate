/** Selection and destructive actions only; navigation and polling remain with the caller. */
import {
  request
} from './api.js?v=studio113auth';
import {
  text
} from './view-dom.js?v=studio113auth';
export class CreationManager {
  constructor({
    afterDelete,
    onError
  }) {
    this.ids = new Set();
    this.afterDelete = afterDelete;
    this.onError = onError;
    this.busy = false;
  }
  reset() {
    this.ids.clear();
    this.update();
  }
  update() {
    const button = document.getElementById('delete-selected');
    button.disabled = this.busy || !this.ids.size;
    button.textContent = `删除所选${this.ids.size?'（'+this.ids.size+'）':''}`;
  }
  selection(parent, id) {
    const input = text('input', '', parent, 'record-selection');
    input.type = 'checkbox';
    input.setAttribute('aria-label', '选择这条创作记录');
    input.checked = this.ids.has(id);
    input.onchange = () => {
      input.checked ? this.ids.add(id) : this.ids.delete(id);
      this.update();
    };
  }
  action(parent, id) {
    const button = text('button', '删除', parent, 'quiet delete-record');
    button.type = 'button';
    button.onclick = () => this.remove([id]);
  }
  async remove(ids = [...this.ids]) {
    if (this.busy || !ids.length) return;
    if (!confirm(`删除${ids.length===1?'这条':ids.length+'条'}创作记录及关联的私有文件？进行中的任务将取消，已保存到手机的照片不受影响。`)) return;
    this.busy = true;
    this.update();
    try {
      await request('/agent/creations/delete', {
        method: 'POST',
        body: {
          job_ids: ids
        }
      });
      this.reset();
      await this.afterDelete();
    } catch (error) {
      this.onError(error.message);
    } finally {
      this.busy = false;
      this.update();
    }
  }
}
