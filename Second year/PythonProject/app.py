import sys
import keras
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

MODEL_PATH = "best.keras"  # Путь к вашей предобученной модели
IMAGE_SIZE = (128, 128)            # Замените на ваш (height, width)
THRESHOLD = 0.70                   # Порог 70%


class InferenceWorker(QThread):
    finished_pred = pyqtSignal(float, float, str)
    error_occurred = pyqtSignal(str)

    def __init__(self, model, image_path: str, image_size: tuple[int, int]):
        super().__init__()
        self.model = model
        self.image_path = image_path
        self.image_size = image_size

    def run(self):
        try:
            img = keras.utils.load_img(self.image_path, target_size=self.image_size)
            img_array = keras.utils.img_to_array(img)
            img_array = keras.ops.expand_dims(img_array, 0)  # batch axis

            predictions = self.model.predict(img_array, verbose=0)
            score = float(keras.ops.sigmoid(predictions[0][0]))

            cat_prob = 1.0 - score
            dog_prob = score

            if cat_prob > THRESHOLD:
                verdict = "Кот"
            elif dog_prob > THRESHOLD:
                verdict = "Собака"
            else:
                verdict = "Неопределено"

            self.finished_pred.emit(cat_prob * 100.0, dog_prob * 100.0, verdict)
        except Exception as exc:
            self.error_occurred.emit(str(exc))


class CatDogApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Определи животное по фото")
        self.setMinimumSize(460, 520)

        self.model = self._load_model()
        self.worker: InferenceWorker | None = None

        self._init_ui()

    def _load_model(self):
        try:
            return keras.models.load_model(MODEL_PATH, compile=False)
        except Exception as exc:
            print(f"Не удалось загрузить модель '{MODEL_PATH}': {exc}")
            return None

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        self.image_label = QLabel("Выберите фото из галереи")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumHeight(300)
        self.image_label.setStyleSheet(
            "border: 1px dashed #888; border-radius: 8px; background: #1e1e1e; color: #ccc;"
        )
        layout.addWidget(self.image_label)

        btn_row = QHBoxLayout()
        self.select_btn = QPushButton("Загрузить фото")
        self.select_btn.clicked.connect(self.pick_image)
        if self.model is None:
            self.select_btn.setEnabled(False)
        btn_row.addWidget(self.select_btn)
        layout.addLayout(btn_row)

        self.verdict_label = QLabel(
            "Результат: —" if self.model is not None else f"Ошибка: файл модели '{MODEL_PATH}' не найден"
        )
        self.verdict_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verdict_label.setStyleSheet("font-size: 18px; font-weight: bold;")
        layout.addWidget(self.verdict_label)

        self.scores_label = QLabel("Кот: — %  |  Собака: — %")
        self.scores_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scores_label.setStyleSheet("font-size: 14px; color: #aaa;")
        layout.addWidget(self.scores_label)

    def pick_image(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите изображение",
            "",
            "Изображения (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not file_path:
            return

        pixmap = QPixmap(file_path)
        if not pixmap.isNull():
            scaled = pixmap.scaled(
                self.image_label.width() - 16,
                self.image_label.height() - 16,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.image_label.setPixmap(scaled)

        self.select_btn.setEnabled(False)
        self.verdict_label.setText("Анализ изображения...")
        self.scores_label.setText("Кот: — %  |  Собака: — %")

        self.worker = InferenceWorker(self.model, file_path, IMAGE_SIZE)
        self.worker.finished_pred.connect(self.on_prediction_ready)
        self.worker.error_occurred.connect(self.on_prediction_error)
        self.worker.finished.connect(self._cleanup_worker)
        self.worker.start()

    def on_prediction_ready(self, cat_pct: float, dog_pct: float, verdict: str):
        self.verdict_label.setText(f"Результат: {verdict}")
        self.scores_label.setText(f"Кот: {cat_pct:.2f}%  |  Собака: {dog_pct:.2f}%")
        self.select_btn.setEnabled(True)

    def on_prediction_error(self, message: str):
        self.verdict_label.setText("Ошибка при обработке фото")
        self.scores_label.setText(message)
        self.select_btn.setEnabled(True)

    def _cleanup_worker(self):
        self.worker = None


def main():
    app = QApplication(sys.argv)
    window = CatDogApp()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()