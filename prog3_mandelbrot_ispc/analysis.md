## Analysis

### original output

view 1,without task
```
[mandelbrot serial]:		[270.648] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[45.247] ms
Wrote image file mandelbrot-ispc.ppm
				(5.98x speedup from ISPC)
```
view 2,without task
```
[mandelbrot serial]:		[170.341] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[32.272] ms
Wrote image file mandelbrot-ispc.ppm
				(5.28x speedup from ISPC)
```
view 1,with task
```
[mandelbrot serial]:		[269.808] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[44.967] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[22.782] ms
Wrote image file mandelbrot-task-ispc.ppm
				(6.00x speedup from ISPC)
				(11.84x speedup from task ISPC).
```
view 2,with task
```
[mandelbrot serial]:		[160.719] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[31.742] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[18.844] ms
Wrote image file mandelbrot-task-ispc.ppm
				(5.06x speedup from ISPC)
				(8.53x speedup from task ISPC)
```

Yeah,so it's noted that there are imbalances between view 1 and view 2(5.98x speedup from view 1,but 5.28x speedup from view 2),especially when we use --task,the imbalances become more serious(11.84x speedup from view 1 with multiple tasks,but just 8.53x speedup from view 2 with multiple tasks)

So it's worth investigating and analysis.
``` 
1.Theoretical maximum SIMD speedup should be 8x from single task,but our actual measurement result show that we just get 5.98x maximum speedup instead of 8x,that happens because of the imbalance tasks between different lanes in SIMD,and the tasks that complete first must wait for the tasks that complete later,that produces the differences between theory and pratice.

Consider the following formula:
```
``` math
Speedup = \frac{\sum_{i=0}^{W-1} t_i}{ \max(t_s)}
```

```
So the speedup of SIMD are limited by the task that is completed finally,and the speedup will be different because the execution time of final task.That is the key causing the imbalances between view 1 and view 2. 
```
```
So then consider the following formula:
```
``` math
U = \frac{\sum_{i=0}^{W-1} n_i}{W \cdot \max_i(n_i)}
```
```
And this is a formula to the lane utilization of SIMD and it's useful to estimate the efficency or effect of SIMD speedup.And a low utilization can cause a not obvious speedup by SIMD.So it can be the main reason that cause the above imbalances.
```
``` 
And then let's estimate three crucial metrics that are worth evaluating.
```
``` math 
S_{total} = \frac{T_{serial}}{T_{ISPC+tasks}}
```

``` math
S_{multicore} = \frac{T_{ISPC}}{T_{ISPC+tasks}}
```

``` math
S_{SIMD} = \frac{T_{serial}}{T_{ISPC}}
``` 

```
So they are worth calculating after measuring because we can find out the speedup effect of SIMD and multiple tasks respectively.And the following formula is useful: 
```
``` math
S_{total} = S_{SIMD} \cdot S_{multcore}
```
```
And after calculating,we can get the following data:
```
<br>

|$View$| $S_{total}$ | $S_{SIMD}$ | $S_{multicore}$ |
|:---| :--- | :--- | :--- |
|$V_1$| 11.84x | 6.00x | 1.97x |
|$V_2$| 8.53x | 5.06x | 1.68x |

<br>

```
Of cause,it's necessary to meansure these data for multiple times to prevent error.But we just evaluate it for demonstrating.
```
### Improved output
view 1,without task,task = 4:
```
[mandelbrot serial]:		[270.428] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[45.132] ms
Wrote image file mandelbrot-ispc.ppm
				(5.99x speedup from ISPC)
```
view 2,without task,task = 4:
```
[mandelbrot serial]:		[161.241] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[31.696] ms
Wrote image file mandelbrot-ispc.ppm
				(5.09x speedup from ISPC)
```
view 1,with task,task = 4:
```
[mandelbrot serial]:		[269.329] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[45.230] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[19.772] ms
Wrote image file mandelbrot-task-ispc.ppm
				(5.95x speedup from ISPC)
				(13.62x speedup from task ISPC)
```
view 2,with task,task = 4:
```
[mandelbrot serial]:		[160.678] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[31.564] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[12.187] ms
Wrote image file mandelbrot-task-ispc.ppm
				(5.09x speedup from ISPC)
				(13.18x speedup from task ISPC)
```
view 1,without task,task = 8:
```
[mandelbrot serial]:		[271.141] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[45.430] ms
Wrote image file mandelbrot-ispc.ppm
				(5.97x speedup from ISPC)
```
view 2,without task,task = 8:
```
[mandelbrot serial]:		[160.965] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[31.619] ms
Wrote image file mandelbrot-ispc.ppm
				(5.09x speedup from ISPC)
```
view 1,with task,task = 8:
```
[mandelbrot serial]:		[270.674] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[45.543] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[13.807] ms
Wrote image file mandelbrot-task-ispc.ppm
				(5.94x speedup from ISPC)
				(19.60x speedup from task ISPC)
```
view 2,with task,task = 8:
```
[mandelbrot serial]:		[161.835] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[31.845] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[8.437] ms
Wrote image file mandelbrot-task-ispc.ppm
				(5.08x speedup from ISPC)
				(19.18x speedup from task ISPC)
```
view 1,with task,task = 16:
```
[mandelbrot serial]:		[272.779] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[45.989] ms
Wrote image file mandelbrot-ispc.ppm
				(5.93x speedup from ISPC)
```
view 2,without task,task = 16:
```
[mandelbrot serial]:		[163.838] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[32.449] ms
Wrote image file mandelbrot-ispc.ppm
				(5.05x speedup from ISPC)
```
view 1,with task,task = 16:
```
[mandelbrot serial]:		[270.430] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[46.379] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[10.020] ms
Wrote image file mandelbrot-task-ispc.ppm
				(5.83x speedup from ISPC)
				(26.99x speedup from task ISPC)
```
view 2,with task,task = 16:
```
[mandelbrot serial]:		[160.924] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[31.626] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[8.556] ms
Wrote image file mandelbrot-task-ispc.ppm
				(5.09x speedup from ISPC)
				(18.81x speedup from task ISPC)
```
view 1,without task,task = 32:
```
[mandelbrot serial]:		[271.382] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[45.562] ms
Wrote image file mandelbrot-ispc.ppm
				(5.96x speedup from ISPC)
```
view 2,without task,task = 32:
```
[mandelbrot serial]:		[161.920] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[31.568] ms
Wrote image file mandelbrot-ispc.ppm
				(5.13x speedup from ISPC)
```
view 1,with task,task = 32:
```
[mandelbrot serial]:		[271.774] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[44.932] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[8.740] ms
Wrote image file mandelbrot-task-ispc.ppm
				(6.05x speedup from ISPC)
				(31.09x speedup from task ISPC)
```
view 2,with task,task = 32:
```
[mandelbrot serial]:		[163.585] ms
Wrote image file mandelbrot-serial.ppm
[mandelbrot ispc]:		[31.992] ms
Wrote image file mandelbrot-ispc.ppm
[mandelbrot multicore ispc]:	[6.419] ms
Wrote image file mandelbrot-task-ispc.ppm
				(5.11x speedup from ISPC)
				(25.48x speedup from task ISPC)
```