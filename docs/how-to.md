# Hello Robot: how to set it up and use it

This guide is shown to the people who install your add-on. Write it for them.

## What it does

Hello Robot looks after the Vigiora Robots you assign to it:

- Every minute it reads each robot (online, firmware, light, battery, Wi-Fi movement) and posts it as a `robot:status` result.
- When the robot feels someone moving nearby (from how people disturb its Wi-Fi signal), it switches the robot's headlight on for 20 seconds, takes a picture and posts a `robot:motion` result.
- If you turn them on: it makes the robot turn to look around, and it plays a melody on the robot's Bluetooth piano.

## Set it up

1. Install the add-on from the Add-ons page of your Vigiora server. Vigiora asks you to allow **robot access**: the add-on can drive your robot and use its camera, light, sensors and Bluetooth. Allow it.
2. Assign your robot camera to `hello-robot`.
3. Leave the robot still for a few seconds: the Wi-Fi movement sensor learns the quiet room first.

![Placeholder screenshot of the add-on's page](../images/screenshot-1.png)

## Settings

| Setting | Default | Meaning |
|---|---|---|
| Light on for (seconds) | 20 | How long the headlight stays on after movement. |
| Wait between reactions (seconds) | 60 | Movement within this time after a reaction is ignored. |
| Post the robot state every (seconds) | 60 | How often a `robot:status` result is posted. |
| Turn to look around on movement | off | Two short turns each way, then stop. The robot drives, so keep the floor around it clear. |
| Melody on the Bluetooth piano on movement | empty | Notes such as `C4:300 E4:300 G4:600`. The robot is away for about 30 seconds while it plays. |

## Stop it

- **Stop** on the add-on's page: it stays installed and does nothing until you press Start.
- **Robot access** switch on the add-on's page: off stops the robot at once, and the add-on can no longer send it commands.
- The robot's **Stop** button always works, whatever the add-on is doing.

## Permissions

`cameras:read` (to know which cameras are assigned), `streams:read` (to take the picture), `events:write` (to post its results) and `robot:control` (to read the robot and send it commands). Every robot command it sends is listed on the add-on's page.

## Troubleshooting

- **No `robot:status` results.** The robot is not assigned to the add-on, or robot access is off.
- **No reaction to movement.** The sensor works only while the wheels are still, and it learns the quiet room first. The robot's own page shows the Wi-Fi movement score.
- **The melody does not play.** The piano must be on and not connected to a phone or tablet, and the robot's battery must be charged.
