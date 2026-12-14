/** Explicit reference context is distinct from the user's current photo attachment. */
import {
  request
} from './api.js?v=studio113auth';
import {
  $,
  visible
} from './view-dom.js?v=studio113auth';
export class ReferenceContext {
  constructor(loadImage) {
    this.id = null;
    this.loadImage = loadImage;
    $('remove-reference').onclick = () => this.clear();
  }
  clear() {
    this.id = null;
    visible('reference-context', false);
    $('reference-preview').removeAttribute('src');
  }
  async select(id) {
    this.clear();
    if (!id) return;
    let data;
    try {
      data = await request('/references/' + id);
    } catch (error) {
      if (error.status === 404) return;
      throw error;
    }
    this.id = data.id;
    $('reference-name').textContent = data.title;
    visible('reference-context', true);
    this.loadImage(data.image_url, $('reference-preview'));
  }
}
