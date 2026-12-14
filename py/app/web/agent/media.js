import {
  request
} from './api.js?v=studio113auth';

export class PreviewImages {
  constructor() {
    this.entries = new Map();
  }
  async show(path, image, signal) {
    if (!path) return;
    const target = new URL(path, location.origin);
    if (target.origin !== location.origin) return;
    image.classList.add('image-loading');
    try {
      let value = this.entries.get(path);
      if (!value) {
        const response = await request(path, {
          signal,
          raw: true
        });
        value = URL.createObjectURL(await response.blob());
        if (signal?.aborted) {
          URL.revokeObjectURL(value);
          return;
        }
        this.entries.set(path, value);
        if (this.entries.size > 32) {
          const oldest = this.entries.keys().next().value;
          URL.revokeObjectURL(this.entries.get(oldest));
          this.entries.delete(oldest);
        }
      }
      if (!signal?.aborted) image.src = value;
    } catch (error) {
      if (error.name !== 'AbortError') {
        image.alt = '图片暂未加载，稍后可重试';
        image.classList.add('image-error');
      }
    } finally {
      image.classList.remove('image-loading');
    }
  }
  clear() {
    for (const value of this.entries.values()) URL.revokeObjectURL(value);
    this.entries.clear();
  }
}

export async function encodePhoto(file) {
  if (!file) return null;
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) throw new Error('请选择 JPG、PNG 或 WebP 图片。');
  if (file.size > 8 * 1024 * 1024) throw new Error('图片请控制在 8MB 以内。');
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.onerror = () => reject(new Error('照片读取失败，请重新选择。'));
    reader.readAsDataURL(file);
  });
}
