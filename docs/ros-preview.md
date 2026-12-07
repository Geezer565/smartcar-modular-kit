# ROS 2 实车只读预览

程序订阅里程计和二维雷达，在终端显示建议车速、车体角速度和前轮转角。底盘串口由原车驱动管理。预览程序不发布驾驶指令。

## 运行条件

- 车载电脑已加载 ROS 2 Humble 和车辆工作区，使用系统 Python 3.10 或兼容版本。
- 底盘与雷达驱动已启动，比赛、遥控和导航程序已退出。检查期间断开电机使能或架空驱动轮。
- 里程计和雷达均有持续输出。同一终端执行以下命令，应分别收到一条带时间戳的消息。

```bash
ros2 topic echo /odom --once --field header
ros2 topic echo /scan --once --qos-reliability best_effort --field header
```

## 启动

首次运行时下载仓库，已有副本可在仓库内执行 `git pull --ff-only`。以下命令中的 `0.25` 为示例轴距，使用时替换为前后轴中心的实测距离。

```bash
git clone https://github.com/Geezer565/smartcar-modular-kit.git
cd smartcar-modular-kit
python3 -m smartcar_kit.ros_preview --wheelbase 0.25
```

| 参数 | 含义 | 默认设置 |
| --- | --- | --- |
| `--wheelbase` | 轴距，单位 m | 必填 |
| `--odom` | 里程计话题 | `/odom` |
| `--scan` | 二维雷达话题 | `/scan` |
| `--mount X Y YAW` | 雷达相对车体的位置（m）和朝向（°），前、左、逆时针为正 | 通过 TF 读取。手动指定时使用水平正装雷达的实测值 |

程序以首次有效位姿为基准，将目标固定在前方 **1 m**、左侧 **0.25 m**，建议速度上限为 **0.15 m/s**。按 `Ctrl+C` 退出，重新启动可重设目标。

## 输出字段

| 字段 | 含义 | 单位 |
| --- | --- | --- |
| `pose` | 里程计坐标系中的平面位置 (x, y) | m |
| `front` | 车头左右 45° 内最近回波到车体原点的距离，`inf` 表示该扇区无有效命中 | m |
| `preview_v` | 建议前进速度 | m/s |
| `yaw_rate` | 建议车体角速度，左转为正 | rad/s |
| `steering` | 按轴距换算并限幅的前轮参考转角，左转为正 | ° |

## 检查与排障

| 状态或现象 | 核查方法 |
| --- | --- |
| `ok` | 正常计算。将纸板移入车头前方的有效量程，观察 `front` 随距离变化 |
| `obstacle` | 达到停车条件，建议车速与转角均为零 |
| `hold`，等待数据或时间戳异常 | 检查话题、驱动、ROS 域和时钟。断流、采样超过 0.3 秒或时间戳超前时，建议值归零 |
| `hold`，缺少坐标变换 | 核对里程计的 `child_frame_id` 和雷达的 `header.frame_id`，检查两者间的 TF |
| `hold`，前方扫描无效 | 核对雷达量程、安装方向以及车头左右 45° 的覆盖范围 |

可用 `ros2 node info /smartcar_readonly_preview` 核对节点的订阅与发布清单。[程序源码](../smartcar_kit/ros_preview.py) · [Humble 集成测试](../tools/check_ros_preview.py)
