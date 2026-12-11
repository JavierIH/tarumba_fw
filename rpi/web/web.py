import serial
import time
import json
from flask import Flask, render_template, Response, request
from flask_socketio import SocketIO
import cv2

# Inicializar la Raspberry Pi y la comunicación serial
device = '/dev/serial0'
ser = serial.Serial(device, 115200)

app = Flask(__name__)
socketio = SocketIO(app)

# Inicializar la webcam
camera = cv2.VideoCapture(0)

# Variables de control de movimiento
speed = 50
max_speed = 255
min_speed = 0
last_dir = [1, 1]

def send_command(left, right):
    global last_dir
    last_dir[0] = 0 if left == 0 else (-1 if left < 0 else 1)
    last_dir[1] = 0 if right == 0 else (-1 if right < 0 else 1)

    data = {"motors": {"left": left, "right": right}}
    json_data = json.dumps(data) + '\n'
    if ser.is_open:
        ser.write(json_data.encode('utf-8'))

@app.route('/')
def index():
    # Página principal con los botones de control
    return render_template('index.html')

@app.route('/move', methods=['POST'])
def move():
    # Recibir comandos de movimiento desde la web
    global speed
    direction = request.form.get('direction')

    if direction == 'forward':
        send_command(speed, speed)
    elif direction == 'backward':
        send_command(-speed, -speed)
    elif direction == 'left':
        send_command(-speed, speed)
    elif direction == 'right':
        send_command(speed, -speed)
    elif direction == 'stop':
        send_command(0, 0)
    elif direction == 'increase_speed':
        if speed + 30 <= max_speed:
            speed += 30
    elif direction == 'decrease_speed':
        if speed - 30 >= min_speed:
            speed -= 30

    return '', 204

def gen_frames():
    # Captura de frames de la webcam para transmitir en tiempo real
    while True:
        success, frame = camera.read()  # Lee un frame de la cámara
        if not success:
            break
        else:
            ret, buffer = cv2.imencode('.jpg', frame)
            frame = buffer.tobytes()
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')

@app.route('/video_feed')
def video_feed():
    # Ruta para transmitir video en tiempo real
    return Response(gen_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5000)
