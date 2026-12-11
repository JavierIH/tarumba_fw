import serial
import time
import json
import argparse
import signal
from evdev import InputDevice, categorize, ecodes

# Argumentos para la velocidad inicial
parser = argparse.ArgumentParser(description="Motor speed control.")
parser.add_argument("speed", nargs="?", default=50, type=int, help="Initial motor speed (default 50)")
args = parser.parse_args()
speed = args.speed

max_speed = 255
min_speed = 0

# Configuración del puerto serial
device = '/dev/serial0'
ser = serial.Serial(device, 115200)

# Configuración del gamepad
gamepad = InputDevice('/dev/input/js0')

last_dir = [1, 1]

def send_command(left, right):
    global last_dir
    last_dir[0] = 0 if left == 0 else (-1 if left < 0 else 1)
    last_dir[1] = 0 if right == 0 else (-1 if right < 0 else 1)

    data = {"motors": {"left": left, "right": right}}
    json_data = json.dumps(data) + '\n'
    if ser.is_open:
        ser.write(json_data.encode('utf-8'))

def handle_exit(signal, frame):
    if ser.is_open:
        send_command(0, 0)
        print("\nExiting and stopping the robot...")
        ser.close()
    exit(0)

signal.signal(signal.SIGINT, handle_exit)

# Mapeo de botones y ejes (estos pueden variar según el modelo del gamepad)
AXIS_LEFT_Y = 1  # Eje vertical del joystick izquierdo
AXIS_LEFT_X = 0  # Eje horizontal del joystick izquierdo
BUTTON_INCREASE_SPEED = 0  # Botón A para aumentar la velocidad
BUTTON_DECREASE_SPEED = 1  # Botón B para disminuir la velocidad
BUTTON_STOP = 2            # Botón X para detener el robot
BUTTON_EXIT = 3            # Botón Y para salir del programa

def normalize_axis(value):
    """Normaliza el valor del eje de -32768 a 32767 en un rango de -1 a 1."""
    return value / 32767 if value >= 0 else value / 32768

try:
    print("Motor control via Gamepad:")
    print("Usa el joystick izquierdo para mover el robot.")
    print("Botón A: Aumentar velocidad")
    print("Botón B: Disminuir velocidad")
    print("Botón X: Detener robot")
    print("Botón Y: Salir")

    for event in gamepad.read_loop():
        if event.type == ecodes.EV_ABS:  # Movimiento del joystick
            if event.code == AXIS_LEFT_Y:
                forward_back = -normalize_axis(event.value)  # Invertimos para que arriba sea positivo
            elif event.code == AXIS_LEFT_X:
                left_right = normalize_axis(event.value)

            # Calculamos las velocidades de los motores
            left_motor = int((forward_back + left_right) * speed)
            right_motor = int((forward_back - left_right) * speed)

            # Limitamos las velocidades al rango permitido
            left_motor = max(min(left_motor, max_speed), -max_speed)
            right_motor = max(min(right_motor, max_speed), -max_speed)

            send_command(left_motor, right_motor)

        elif event.type == ecodes.EV_KEY:  # Botones del gamepad
            if event.value == 1:  # Botón presionado
                if event.code == BUTTON_INCREASE_SPEED:
                    speed = min(speed + 30, max_speed)
                    print(f"Speed increased: {speed}")
                    send_command(last_dir[0] * speed, last_dir[1] * speed)

                elif event.code == BUTTON_DECREASE_SPEED:
                    speed = max(speed - 30, min_speed)
                    print(f"Speed decreased: {speed}")
                    send_command(last_dir[0] * speed, last_dir[1] * speed)

                elif event.code == BUTTON_STOP:
                    send_command(0, 0)
                    print("Robot stopped.")

                elif event.code == BUTTON_EXIT:
                    print("Exiting...")
                    break

finally:
    handle_exit(None, None)
