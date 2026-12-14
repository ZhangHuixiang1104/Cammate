import {
  request,
  setToken,
  hasToken
} from '/agent/assets/api.js?v=studio114web';
export {
  setToken,
  hasToken
};
export const get = path => request(path);
export const send = (path, body, method = 'POST') => request(path, {
  method,
  body
});
export const remove = path => request(path, {
  method: 'DELETE'
});
export async function photo(file) {
  if (!file || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) throw Error('请选择JPG、PNG或WebP图片');
  if (file.size > 8 * 1024 * 1024) throw Error('参考图片请控制在8MB以内');
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.onerror = () => reject(Error('图片读取失败'));
    reader.readAsDataURL(file);
  });
}
