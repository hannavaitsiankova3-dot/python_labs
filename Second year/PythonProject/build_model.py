import os
import numpy as np
import tensorflow as tf
import keras
from keras import layers

# ----------------------------------------------------------------------
# Настройки скорости
# ----------------------------------------------------------------------
image_size = (128, 128)   # было 180x180: ~2x меньше вычислений
batch_size = 64
epochs = 5
USE_PRETRAINED = False    # True = MobileNetV2 с замороженной базой (самый быстрый путь)

AUTOTUNE = tf.data.AUTOTUNE

gpus = tf.config.list_physical_devices("GPU")
if gpus:
    # На GPU смешанная точность даёт ускорение в ~1.5-3 раза
    keras.mixed_precision.set_global_policy("mixed_float16")
else:
    print("ВНИМАНИЕ: GPU не найден, обучение идёт на CPU.")


def clear_not_valid_images():
    num_skipped = 0
    for folder_name in ("Cat", "Dog"):
        folder_path = os.path.join("PetImages", folder_name)
        for fname in os.listdir(folder_path):
            fpath = os.path.join(folder_path, fname)
            try:
                with open(fpath, "rb") as fobj:
                    if b"JFIF" not in fobj.peek(10):
                        raise ValueError("not JFIF")
                # Реально декодируем файл тем же декодером, что и при обучении
                tf.io.decode_image(
                    tf.io.read_file(fpath), channels=3, expand_animations=False
                )
            except Exception:
                num_skipped += 1
                os.remove(fpath)  # удаляем битые картинки
    print(f"Deleted {num_skipped} images.")


clear_not_valid_images()

# ----------------------------------------------------------------------
# Данные
# ----------------------------------------------------------------------
train_ds, val_ds = keras.utils.image_dataset_from_directory(
    "PetImages",
    validation_split=0.2,
    subset="both",
    seed=1337,
    image_size=image_size,
    batch_size=batch_size,
)


def to_uint8(img, label):
    return tf.cast(img, tf.uint8), label


# Декодирование JPEG - главный расход на CPU. Делаем его один раз и кэшируем
# в памяти (uint8, 128x128x3 -> около 1 ГБ на весь датасет).
# Аугментация остаётся внутри модели, поэтому на кэш не влияет.
train_ds = (
    train_ds.map(to_uint8, num_parallel_calls=AUTOTUNE)
    .unbatch()
    .cache()
    .shuffle(2048)
    .batch(batch_size)
    .prefetch(AUTOTUNE)
)
val_ds = val_ds.map(to_uint8, num_parallel_calls=AUTOTUNE).cache().prefetch(AUTOTUNE)

# Аугментация - один раз, внутри модели (на inference автоматически отключается)
data_augmentation = keras.Sequential(
    [
        layers.RandomFlip("horizontal"),
        layers.RandomRotation(0.1),
    ]
)


# ----------------------------------------------------------------------
# Модели
# ----------------------------------------------------------------------
def make_model(input_shape):
    """Лёгкая версия исходной сети: фильтры 32/64/128/256 вместо 128/256/512/728/1024."""
    inputs = keras.Input(shape=input_shape)
    x = layers.Rescaling(1.0 / 255)(inputs)
    x = data_augmentation(x)

    x = layers.Conv2D(32, 3, strides=2, padding="same", use_bias=False)(x)
    x = layers.BatchNormalization()(x)
    x = layers.Activation("relu")(x)

    previous_block_activation = x

    for size in [64, 128, 256]:
        # Обычные Conv2D вместо SeparableConv2D: на малых ширинах они быстрее,
        # особенно на CPU (depthwise-свёртки там очень медленные при обучении).
        x = layers.Conv2D(size, 3, padding="same", use_bias=False)(x)
        x = layers.BatchNormalization()(x)
        x = layers.Activation("relu")(x)

        x = layers.Conv2D(size, 3, padding="same", use_bias=False)(x)
        x = layers.BatchNormalization()(x)
        x = layers.Activation("relu")(x)

        x = layers.MaxPooling2D(3, strides=2, padding="same")(x)

        residual = layers.Conv2D(size, 1, strides=2, padding="same")(
            previous_block_activation
        )
        x = layers.add([x, residual])
        previous_block_activation = x

    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.25)(x)
    outputs = layers.Dense(1, activation=None, dtype="float32")(x)  # logits
    return keras.Model(inputs, outputs)


def make_pretrained_model(input_shape):
    """Предобученный MobileNetV2: учится только голова, обычно >95% за 1-2 эпохи."""
    base = keras.applications.MobileNetV2(
        input_shape=input_shape, include_top=False, weights="imagenet"
    )
    base.trainable = False

    inputs = keras.Input(shape=input_shape)
    x = data_augmentation(inputs)
    x = keras.applications.mobilenet_v2.preprocess_input(x)  # 0..255 -> [-1, 1]
    x = base(x, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.Dropout(0.2)(x)
    outputs = layers.Dense(1, activation=None, dtype="float32")(x)
    return keras.Model(inputs, outputs)


input_shape = image_size + (3,)
model = make_pretrained_model(input_shape) if USE_PRETRAINED else make_model(input_shape)
model.summary()

callbacks = [
    keras.callbacks.ModelCheckpoint(
        "best.keras", monitor="val_acc", mode="max", save_best_only=True
    ),
]
model.compile(
    optimizer=keras.optimizers.Adam(3e-4 if not USE_PRETRAINED else 1e-3),
    loss=keras.losses.BinaryCrossentropy(from_logits=True),
    metrics=[keras.metrics.BinaryAccuracy(name="acc", threshold=0.0)],
)
model.fit(
    train_ds,
    epochs=epochs,
    callbacks=callbacks,
    validation_data=val_ds,
)

# ----------------------------------------------------------------------
# Предсказание
# ----------------------------------------------------------------------
img = keras.utils.load_img("PetImages/Cat/6779.jpg", target_size=image_size)
img_array = keras.utils.img_to_array(img)
img_array = keras.ops.expand_dims(img_array, 0)  # batch axis

predictions = model.predict(img_array)
score = float(keras.ops.sigmoid(predictions[0][0]))
print(f"This image is {100 * (1 - score):.2f}% cat and {100 * score:.2f}% dog.")