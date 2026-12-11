import serial
import time
import json
import argparse
import getch
import signal


parser = argparse.ArgumentParser(description="Motor speed control.")
parser.add_argument("speed", nargs="?", default=50, type=int, help="Initial motor speed (default 50)")
args = parser.parse_args()
speed = args.speed

max_speed = 255
min_speed = 0

device = '/dev/serial0'
ser = serial.Serial(device, 115200)

last_dir = [1, 1]

def send_command(left, right):
    global last_dir
    last_dir[0] = 0 if left == 0 else (-1 if left < 0 else 1)
    last_dir[1] = 0 if right == 0 else (-1 if right < 0 else 1)

    data = {"motors": {"left": left, "right": right}}
    json_data = json.dumps(data) + '\n'
    if ser.is_open:  # Check if the port is open
        ser.write(json_data.encode('utf-8'))

def handle_exit(signal, frame):
    if ser.is_open:  # Check if the serial port is open
        send_command(0, 0)  # Stop the motors when exiting
        print("\nExiting and stopping the robot...")
        ser.close()
    exit(0)

signal.signal(signal.SIGINT, handle_exit)  # Catch Ctrl+C and call handle_exit

try:
    print("Motor control:")
    print("↑: Move forward")
    print("↓: Move backward")
    print("←: Turn left")
    print("→: Turn right")
    print("Q: Increase speed")
    print("Z: Decrease speed")
    print("Space: Stop robot")
    print("Esc: Exit")

    running = True
    while running:
        key = getch.getch()

        if key == '\x1b':  # ESC key
            next_key = getch.getch()  # Read the next character
            if next_key == '[':
                arrow_key = getch.getch()  # Read the arrow key
                if arrow_key == 'A':  # Up arrow
                    send_command(speed, speed)
                    print(f"Moving forward: ({speed}, {speed})")
                elif arrow_key == 'B':  # Down arrow
                    send_command(-speed, -speed)
                    print(f"Moving backward: (-{speed}, -{speed})")
                elif arrow_key == 'C':  # Right arrow
                    send_command(speed, -speed)
                    print(f"Turning right: ({speed}, -{speed})")
                elif arrow_key == 'D':  # Left arrow
                    send_command(-speed, speed)
                    print(f"Turning left: (-{speed}, {speed})")
            continue  # Continue to the next iteration of the loop

        elif key == 'q':  # Increase speed
            if speed + 30 <= max_speed:
                speed += 30
            else:
                speed = max_speed
            print(f"Speed increased: {speed}")
            send_command(last_dir[0] * speed, last_dir[1] * speed)  # Re-send last command with updated speed

        elif key == 'z':  # Decrease speed
            if speed - 30 >= min_speed:
                speed -= 30
            else:
                speed = min_speed
            print(f"Speed decreased: {speed}")
            send_command(last_dir[0] * speed, last_dir[1] * speed)  # Re-send last command with updated speed

        elif key == ' ':  # Space bar to stop the robot
            send_command(0, 0)
            print("Robot stopped.")

finally:
    handle_exit(None, None)
