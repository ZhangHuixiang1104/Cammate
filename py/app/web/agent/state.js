export function createScope() {
  let version = 0;
  let controller = new AbortController();
  const timers = new Set();
  return {
    get version() {
      return version;
    },
    get signal() {
      return controller.signal;
    },
    current(value) {
      return value === version && !controller.signal.aborted;
    },
    later(operation, delay) {
      const timer = setTimeout(() => {
        timers.delete(timer);
        operation();
      }, delay);
      timers.add(timer);
    },
    reset() {
      version++;
      controller.abort();
      controller = new AbortController();
      for (const timer of timers) clearTimeout(timer);
      timers.clear();
      return version;
    },
  };
}

export const runActive = status => ['queued', 'running', 'confirming'].includes(status);
export const jobActive = status => ['queued', 'running'].includes(status);
export const statuses = {
  queued: '等待处理',
  running: '正在处理',
  awaiting_confirmation: '等待你确认',
  confirming: '正在提交创作',
  submitted: '创作已提交',
  completed: '本轮已完成',
  success: '作品已生成',
  failed: '处理未成功',
  canceled: '已取消',
};
export const toolLabels = {
  search_nearby_photo_spots: '寻找附近地点',
  get_walking_route: '查询步行路线',
  get_current_shooting_conditions: '查询当地拍摄天气',
  search_locations: '核对拍摄地点',
  get_shooting_conditions: '查询天气与日出日落',
  analyze_photo: '分析照片的构图与光线',
  search_photography_knowledge: '整理摄影建议',
  search_knowledge: '整理摄影建议',
  search_reference_photos: '挑选参考作品',
  prepare_creation_plan: '整理创作方案',
  prepare_plan: '整理创作方案',
  search_references: '挑选参考作品',
  propose_creation_plan: '整理创作方案',
};
