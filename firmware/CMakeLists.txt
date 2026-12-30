cmake_minimum_required(VERSION 3.20)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
project(eth_probe C ASM)
set(CMAKE_C_STANDARD 11)

file(TO_CMAKE_PATH "$ENV{USERPROFILE}$ENV{HOME}" _home)
if(DEFINED ENV{USERPROFILE})
  file(TO_CMAKE_PATH "$ENV{USERPROFILE}" _home)
endif()
set(CUBE_F4_DIR "${_home}/STM32Cube/Repository/STM32Cube_FW_F4_V1.28.3"
    CACHE PATH "STM32CubeF4 package (HAL, CMSIS, LwIP)")
if(NOT EXISTS "${CUBE_F4_DIR}/Drivers/STM32F4xx_HAL_Driver")
  message(FATAL_ERROR "STM32CubeF4 not found, pass -DCUBE_F4_DIR=<path>")
endif()

set(HAL ${CUBE_F4_DIR}/Drivers/STM32F4xx_HAL_Driver)
set(DEV ${CUBE_F4_DIR}/Drivers/CMSIS/Device/ST/STM32F4xx)
set(LWIP ${CUBE_F4_DIR}/Middlewares/Third_Party/LwIP/src)

file(GLOB LWIP_SRC ${LWIP}/core/*.c ${LWIP}/core/ipv4/*.c)
add_library(vendor OBJECT
  ${DEV}/Source/Templates/system_stm32f4xx.c
  ${HAL}/Src/stm32f4xx_hal.c
  ${HAL}/Src/stm32f4xx_hal_cortex.c
  ${HAL}/Src/stm32f4xx_hal_rcc.c
  ${HAL}/Src/stm32f4xx_hal_gpio.c
  ${HAL}/Src/stm32f4xx_hal_eth.c
  ${LWIP_SRC}
  ${LWIP}/netif/ethernet.c
  ${LWIP}/apps/netbiosns/netbiosns.c)

set(PROBE_STATIC_IP "" CACHE STRING "Fixed IPv4 address (/24); empty = DHCP")

add_executable(eth_probe
  ${DEV}/Source/Templates/gcc/startup_stm32f407xx.s
  src/main.c src/eth_netif.c src/dap_tcp.c src/dap.c src/swd.c src/swim.c)

foreach(t vendor eth_probe)
  target_include_directories(${t} PRIVATE src port)
  target_include_directories(${t} SYSTEM PRIVATE
    ${HAL}/Inc ${DEV}/Include ${CUBE_F4_DIR}/Drivers/CMSIS/Include ${LWIP}/include)
  target_compile_definitions(${t} PRIVATE STM32F407xx USE_HAL_DRIVER)
  target_compile_options(${t} PRIVATE
    -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
    -ffunction-sections -fdata-sections -g3)
endforeach()
target_compile_options(vendor PRIVATE -w -O2)
target_compile_options(eth_probe PRIVATE $<$<COMPILE_LANGUAGE:C>:-Wall -Wextra -O2>)

if(PROBE_STATIC_IP)
  target_compile_definitions(eth_probe PRIVATE PROBE_STATIC_IP="${PROBE_STATIC_IP}")
endif()
target_link_libraries(eth_probe PRIVATE vendor)
target_link_options(eth_probe PRIVATE
  -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
  -T${CMAKE_SOURCE_DIR}/stm32f407vg.ld --specs=nano.specs --specs=nosys.specs
  -Wl,--gc-sections -Wl,-Map=eth_probe.map -Wl,--no-warn-rwx-segments)
set_target_properties(eth_probe PROPERTIES SUFFIX .elf
  LINK_DEPENDS ${CMAKE_SOURCE_DIR}/stm32f407vg.ld)
add_custom_command(TARGET eth_probe POST_BUILD
  COMMAND ${CMAKE_OBJCOPY} -O ihex eth_probe.elf eth_probe.hex
  COMMAND ${CMAKE_SIZE} eth_probe.elf)
