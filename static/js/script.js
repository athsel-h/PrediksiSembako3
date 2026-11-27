const fileInput = document.getElementById('files');
const fileNames = document.getElementById('file-names');
if (fileInput && fileNames) {
  fileInput.addEventListener('change', () => {
    const files = Array.from(fileInput.files || []);
    if (!files.length) fileNames.textContent = 'Belum ada file dipilih';
    else if (files.length > 11) fileNames.textContent = `Dipilih ${files.length} file — batas maksimal 11`;
    else fileNames.textContent = files.map(file => file.name).join(', ');
  });
}
