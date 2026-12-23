import type {Translate} from './i18n';
import type {RebuildPlan} from './types';

// Only messages from the workspace API are mapped. Keep unknown diagnostics intact.
const errors = {
  'The project changed. Reopen the rebuild preview.': '项目已更改，请重新打开重建预览。',
  'No active workspace process for this job.': '此任务没有可由工作台停止的进程。',
  'create failed': '创建项目失败',
  'could not start': '无法开始生成',
  'save failed': '保存失败',
  'delete failed': '删除项目失败',
  'Failed to fetch': '无法连接工作台服务',
  'invalid job id': '项目 ID 无效',
  'path escapes outputs': '路径超出输出目录',
  'path escapes the job': '路径超出项目目录',
  'job not found': '找不到项目',
  'the job is running; stop it before editing': '请先停止运行，再编辑项目',
  'another edit on this job is still in progress': '此项目还有修改正在进行中',
  'idea is required': '请填写创意',
  'idea must be 2000 characters or fewer': '创意不能超过 2000 字',
  'The screenplay is empty.': '剧本内容为空',
  'Split the screenplay into parts of up to 60,000 characters before importing.': '剧本超过 60000 字，请拆分后再导入',
  'A structured JSON bundle is required.': '需要一个结构化 JSON 包',
  'artifact not found': '找不到文件',
  'body too large': '请求内容过大',
  'kind must be chain, screenplay or storyboard': '编辑类型必须是 chain、screenplay 或 storyboard',
  'Image data is missing.': '缺少图片数据',
  'job is required': '请选择项目',
  'Review and rebuild pending changes before resuming.': '有未重建的修改，请先用「重新生成」处理，或使用 rebuild 接口',
  'Restarting from script would overwrite the edited plot chain.': '网页端不允许从 script 重做（会丢掉已编辑的情节链）',
  'stop the run before deleting it': '请先停止运行，再删除项目',
  'Invalid setting. Check backend, coding authentication, reference mode and numbers.': '请检查后端、编程认证方式、参考模式和数值设置。',
  'Unknown WorldMax setting': '未知的 WorldMax 配置项',
  'the plot chain is missing; edit or generate it first': '请先编辑或生成情节链',
  'storyboard payload must contain a non-empty shots list': '分镜至少需要一个镜头',
  'the script text is empty': '剧本内容为空',
  'the bundle must be a JSON object': '剧本包必须是 JSON 对象',
  'the uploaded image is missing': '未收到上传的图片',
  'the world revision instruction is empty': '请填写世界修改说明',
  'the world revision instruction is longer than 4000 characters': '世界修改说明不能超过 4000 字',
  'the world is not built yet': '世界还没有建好。',
  "the chain changed the world's inputs; rebuild the world before revising it": '请先重建世界，再修改',
  'no shots were selected': '未选择镜头',
};

export function workspaceError(raw: string, en: boolean): string {
  if (!raw) return '';
  const pair = Object.entries(errors).find(([english, chinese]) => raw === english || raw === chinese);
  if (pair) return pair[en ? 0 : 1];
  if (!en) {
    if (raw.startsWith('pipeline exited with code ')) return raw.replace('pipeline exited with code ', '流水线退出，退出码 ');
    if (raw.startsWith('could not read ')) return raw.replace('could not read ', '无法读取文件 ');
    if (raw.startsWith('Invalid value for ')) return raw.replace('Invalid value for ', '无效配置值 · ');
    if (raw.startsWith('Invalid .env syntax on line ')) return raw.replace('Invalid .env syntax on line ', '.env 语法错误，行号 ');
  }
  return (en ? 'Request failed · ' : '请求失败 · ') + raw;
}

export function planLabel(plan: RebuildPlan, t: Translate, label: (key: string) => string): string {
  const count = plan.action.shots?.length;
  if (count && (plan.counts.video_clips !== count || plan.counts.image_calls !== count)) {
    return label(plan.label);
  }
  if (count && plan.action.type === 'shots') return t('rebuildPlans.rebuildProxiesReferenceFramesAndClips', {count});
  if (count && plan.action.type === 'media') return t('rebuildPlans.regenerateReferenceFramesAndClipsFor', {count});
  return label(plan.label);
}
