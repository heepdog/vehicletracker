document.querySelectorAll("[data-image-uploader]").forEach((uploader) => {
  const form = uploader.closest("form");
  const inputs = [...uploader.querySelectorAll('input[type="file"]')];
  const preview = uploader.querySelector("[data-image-preview]");
  const modal = uploader.querySelector("dialog");
  const allowMultiple = uploader.dataset.multiple === "true";

  const selectedFiles = () => inputs.flatMap((input) => [...input.files]);

  const renderPreview = () => {
    preview.replaceChildren();
    const files = allowMultiple ? selectedFiles() : selectedFiles().slice(0, 1);
    for (const file of files) {
      if (!file.type.startsWith("image/")) continue;
      const url = URL.createObjectURL(file);
      const image = document.createElement("img");
      image.src = url;
      image.className = "preview-thumb";
      image.onload = () => URL.revokeObjectURL(url);
      preview.appendChild(image);
    }
  };

  inputs.forEach((input) => input.addEventListener("change", renderPreview));
  form.addEventListener("submit", () => {
    if (selectedFiles().length > 0) modal.showModal();
  });
});
