// 位置只保存在本页内存；退出或清除后不再随消息发送。
let selected = null;
export function receiveLocation(value) {
  selected = value && Number.isFinite(value.latitude) && Number.isFinite(value.longitude) ? value : null;
  const hint = document.getElementById('location-context');
  if (hint) {
    hint.textContent = selected ? '已使用本次位置；附近地点查询由高德提供' : '未使用手机位置，可手动填写城市';
    hint.hidden = !selected;
  }
}
export function currentLocation() {
  if (selected && Date.now() / 1000 - selected.captured_at > 600) receiveLocation(null);
  return selected;
}
window.CammateLocation = {
  receive: receiveLocation
};
