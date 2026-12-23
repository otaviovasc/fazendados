import cv2
cam = cv2.VideoCapture(__import__('sys').argv[1], cv2.CAP_V4L2)
try:
    while True:
        ok, frame = cam.read()
        if not ok:
            raise SystemExit('Falha na captura')
        cv2.imshow('MilkMeter', frame)
        if cv2.waitKey(30) & 255 == ord('q'):
            break
finally:
    cam.release()
    cv2.destroyAllWindows()
