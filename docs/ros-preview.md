# 上车看速度和转向

把车停在原地，打开终端，就能看见控制程序根据真实里程计和雷达算出的建议。这个示例只订阅传感器并打印结果。底盘串口继续由车上原有的驱动管理。程序不向底盘、转向或速度话题发消息。

## 先准备好车

1. 退出已有的比赛驾驶、遥控和导航程序，断开驱动电机使能或架空驱动轮。预览不会阻止其他程序控制车。
2. 在上位机按本车平时的方式启动底盘驱动和雷达驱动。每个驱动只开一份。加载 ROS 2 Humble 环境和本车的工作区。
3. 运行下面三条命令。前两条应各收到一条带时间戳的消息，第三条确认当前解释器能加载所需模块。

```bash
ros2 topic echo /odom --once --field header
ros2 topic echo /scan --once --qos-reliability best_effort --field header
python3 -c "import rclpy, nav_msgs.msg, sensor_msgs.msg, tf2_ros"
```

## 开始预览

首次下载仓库。已有副本可在仓库内执行 `git pull --ff-only`。

```bash
git clone https://github.com/Geezer565/smartcar-modular-kit.git
cd smartcar-modular-kit
python3 -m smartcar_kit.ros_preview --wheelbase 0.25
```

把示例中的 **0.25** 换成本车前后轴中心的距离，单位为米。使用随 Humble 安装的系统 Python，从仓库根目录启动。这一入口支持 Python 3.10，独立运行；仓库其他演示的环境要求见 [README](../README.md)。话题名不同可追加 `--odom /自己的里程话题 --scan /自己的雷达话题`。

默认从 TF 读取雷达到车体的安装关系，车体名取自里程计的 `child_frame_id`。若车上没有发布该关系，且雷达水平、正面朝上，可以手动传入量过的安装位置和朝向。例如 `--mount 0.10 0 90` 表示位于车体原点前方 10 厘米、雷达的零度方向朝左。该组数字仅用于解释参数。坐标正方向为前、左，角度以度计。

## 看懂第一行结果

目标固定在**首次有效位置的正前方 1 米、左侧 25 厘米**。建议速度上限为 0.15 m/s。推动车辆时目标留在原处；要以新的位置为起点，按 Ctrl+C 后重新运行。

| 显示 | 怎样读 |
| --- | --- |
| `pose` | 里程计报告的平面位置，单位为米 |
| `front` | 车头左右 45° 内最近的有效回波，到车体原点的距离。单位为米，`inf` 表示此扇区未收到有效命中 |
| `preview_v` | 建议的前进速度，单位为米/秒 |
| `yaw_rate` | 建议的车体转弯快慢，单位为弧度/秒 |
| `steering` | 按轴距换算的前轮参考角度，正值向左。示例对角度采用工具箱默认限幅，具体舵机需要单独标定 |

**可以在车旁做两个观察。** 保持底盘静止，把纸板放到车头前方，让它进入雷达有效量程。距离变小时注意 `front`，达到停车条件时状态变成 `obstacle`，建议速度和转角归零。然后退出雷达驱动，终端应显示 `hold` 和零建议。重新启动雷达后，数据恢复即可继续预览。按 **Ctrl+C** 退出。

## 终端一直显示 hold

- `waiting for fresh odometry/lidar` 表示还没有数据或接收中断。核对话题、驱动和 ROS 域。接收端采用 best effort，可匹配常用的两种传感器可靠性设置。
- `timestamp stale or ahead` 表示采样时间超过 0.3 秒或晚于当前 ROS 时钟。核对设备时间与上位机时钟。
- 提示坐标变换缺失时，核对两个消息的坐标系，并用 `ros2 run tf2_ros tf2_echo 车体坐标名 雷达坐标名` 确认安装关系。
- `invalid front return` 或 `scan does not cover the front sector` 表示前方有无效读数或视野不足。请核对实际量程、安装方向和雷达数据。当前示例针对水平二维雷达与前进行驶。

可在另一个终端运行 `ros2 node info /smartcar_readonly_preview`。订阅清单会列出输入，发布清单通常只有 ROS 的日志和参数事件。[查看只读程序](../smartcar_kit/ros_preview.py) · [查看 Humble 测试](../tools/check_ros_preview.py)
