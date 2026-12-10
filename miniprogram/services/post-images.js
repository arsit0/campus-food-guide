function invoke(target, method, options) {
  return new Promise((success, fail) => target[method]({ ...options, success, fail }))
}

function managed(path) {
  return typeof path === 'string' && path.startsWith(wx.env.USER_DATA_PATH + '/note-') &&
    /^note-[\w-]+\.(?:jpg|jpeg|png|webp|heic|heif|gif)$/i.test(path.slice(wx.env.USER_DATA_PATH.length + 1))
}

function removeImages(paths) {
  const files = wx.getFileSystemManager()
  paths.filter(managed).forEach(filePath => files.unlink({ filePath, fail() {} }))
}

async function pickImages(count) {
  let result
  if (wx.chooseMedia) {
    result = await invoke(wx, 'chooseMedia', { count, mediaType: ['image'], sourceType: ['album', 'camera'], sizeType: ['compressed'] })
  } else {
    const selection = await invoke(wx, 'chooseImage', { count, sizeType: ['compressed'], sourceType: ['album', 'camera'] })
    result = { tempFiles: selection.tempFiles.map(file => ({ tempFilePath: file.path, size: file.size })) }
  }

  const files = wx.getFileSystemManager()
  const saved = []
  try {
    for (const [index, file] of result.tempFiles.slice(0, count).entries()) {
      let source = file.tempFilePath
      if (file.size > 2 * 1024 * 1024 && wx.compressImage) {
        const image = await invoke(wx, 'compressImage', { src: source, quality: 72 }).catch(() => null)
        if (image) source = image.tempFilePath
      }
      const extension = (source.match(/\.(jpe?g|png|gif|webp|heic|heif)$/i) || [null, 'jpg'])[1]
      const filePath = wx.env.USER_DATA_PATH + '/note-' + Date.now() + '-' + Math.random().toString(36).slice(2) + '-' + index + '.' + extension
      await invoke(files, 'saveFile', { tempFilePath: source, filePath })
      saved.push(filePath)
    }
    return saved
  } catch (error) {
    removeImages(saved)
    throw new Error('图片保存失败，请检查设备存储后重试')
  }
}

function preview(images, index) {
  if (images[index]) wx.previewImage({ urls: images, current: images[index] })
}

function missingImages(images) {
  const files = wx.getFileSystemManager()
  return images.filter(filePath => {
    try { files.accessSync(filePath); return false } catch (_) { return true }
  })
}

module.exports = { pickImages, preview, removeImages, missingImages }
