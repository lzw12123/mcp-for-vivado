`timescale 1ns/1ps

module tb_breathing_led_top;
    localparam integer DIVIDER_BITS = 5;
    localparam integer PHASE_WIDTH = 5;
    localparam integer PWM_WIDTH = PHASE_WIDTH - 1;
    localparam integer PWM_PERIOD = 1 << PWM_WIDTH;

    reg clk = 1'b0;
    reg rst_n = 1'b0;
    wire led0;
    wire led1;
    wire led2;

    breathing_led_top #(
        .DIVIDER_BITS(DIVIDER_BITS),
        .PHASE_WIDTH(PHASE_WIDTH)
    ) dut (
        .clk(clk),
        .rst_n(rst_n),
        .led0(led0),
        .led1(led1),
        .led2(led2)
    );

    always #5 clk = ~clk;

    task automatic sample_and_check;
        integer i;
        integer high0;
        integer high1;
        integer high2;
        reg [PWM_WIDTH-1:0] b0;
        reg [PWM_WIDTH-1:0] b1;
        reg [PWM_WIDTH-1:0] b2;
        begin
            @(posedge clk);
            while (!dut.phase_tick) begin
                @(posedge clk);
            end

            @(posedge clk);
            b0 = dut.brightness0;
            b1 = dut.brightness1;
            b2 = dut.brightness2;

            high0 = 0;
            high1 = 0;
            high2 = 0;
            for (i = 0; i < PWM_PERIOD; i = i + 1) begin
                high0 = high0 + led0;
                high1 = high1 + led1;
                high2 = high2 + led2;
                @(posedge clk);
            end

            if ((b0 + b1) !== {PWM_WIDTH{1'b1}}) begin
                $fatal(1, "led0/led1 are not complementary: phase0=%0d b0=%0d b1=%0d", dut.phase0, b0, b1);
            end
            if (high0 !== b0) begin
                $fatal(1, "led0 PWM duty mismatch: phase0=%0d expected=%0d got=%0d", dut.phase0, b0, high0);
            end
            if (high1 !== b1) begin
                $fatal(1, "led1 PWM duty mismatch: phase0=%0d expected=%0d got=%0d", dut.phase0, b1, high1);
            end
            if (high2 !== b2) begin
                $fatal(1, "led2 PWM duty mismatch: phase0=%0d expected=%0d got=%0d", dut.phase0, b2, high2);
            end

            $display(
                "CHECKPOINT phase0=%0d phase2=%0d brightness0=%0d brightness1=%0d brightness2=%0d duty0=%0d duty1=%0d duty2=%0d",
                dut.phase0,
                dut.phase2,
                b0,
                b1,
                b2,
                high0,
                high1,
                high2
            );
        end
    endtask

    task automatic advance_phase_ticks(input integer ticks);
        integer j;
        begin
            for (j = 0; j < ticks; j = j + 1) begin
                @(posedge clk);
                while (!dut.phase_tick) begin
                    @(posedge clk);
                end
            end
        end
    endtask

    initial begin
        repeat (4) @(posedge clk);
        rst_n = 1'b1;

        sample_and_check;
        advance_phase_ticks(64);
        sample_and_check;
        advance_phase_ticks(63);
        sample_and_check;

        $display("BREATHING_LED_TB_PASS");
        $finish;
    end
endmodule
