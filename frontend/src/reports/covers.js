export const REPORT_COVERS = [
  { id: 'overview', name: '指标总览' },
  { id: 'trend', name: '趋势对比' },
  { id: 'target', name: '目标进度' },
  { id: 'distribution', name: '占比构成' },
  { id: 'heatmap', name: '热力分布' },
  { id: 'indicators', name: '指标追踪' },
  { id: 'comparison', name: '分类对比' },
  { id: 'structure', name: '结构分析' },
  { id: 'contribution', name: '变化贡献' },
  { id: 'forecast', name: '预测区间' },
].map(cover => ({ ...cover, url: `/report-covers/${cover.id}.jpg` }))

export const reportCover = id => REPORT_COVERS.find(cover => cover.id === id)

export async function reportCoverDataUrl(cover, signal) {
  const response = await fetch(cover.url, { signal })
  if (!response.ok || response.headers.get('Content-Type')?.split(';')[0] !== 'image/jpeg') {
    throw new Error('封面图片无法读取')
  }
  const image = await response.blob()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(image)
  })
}
